"""
Garments for the atelier characters.

Every garment is cut from the body's own cross-sections (body.Body.torso_ring / arm_ring / leg_ring) plus an
ease, so layers stack by construction: skin < legwear < shirt < jacket < coat. Open edges get an inner side
and a rim (mesh.solidify), free-hanging cloth is skinned to the shared spring chains (skirt_NN_J /
coattail_NN_J, the bones the runtime's cloth springs drive).

Colour and trim are painted into a per-character atlas (paint.Atlas): each part owns a rectangle and its
UVs (u round the body, v from hem to top) address hem bands, piping, gradients and motifs directly.

A design lists its garments as (kind, params) pairs; Kit.wear() dispatches to the functions below and
records which skin the outfit leaves visible (Kit.skin).
"""

import hashlib
import math
import pickle

import numpy as np

from .. import skeleton as S
from . import folds as F
from . import mesh as M
from . import paint as P

CLOTH_CHAINS = 8
CLOTH_Z = 0.86
CLOTH_SEG = 0.11
CLOTH_RX, CLOTH_RY = 0.163, 0.115


def cloth_bone_specs(prefix):
    """[(name, parent, head, tail, deform)] of one shared hem chain ring (identical for every character, so
    the cast skeleton has a single set)."""
    out = []
    for k in range(CLOTH_CHAINS):
        a = 2 * math.pi * k / CLOTH_CHAINS
        d = np.array([math.sin(a), -math.cos(a), 0.0])
        parent = ("thigh_l" if d[0] > 0 else "thigh_r") if abs(math.sin(a)) > 0.38 else "pelvis"
        p = np.array([d[0] * CLOTH_RX, d[1] * CLOTH_RY, CLOTH_Z])
        for j in range(1, 4):
            seg = CLOTH_SEG if j < 3 else 0.03
            q = p + np.array([0.0, 0.0, -seg]) + d * (0.025 if j < 3 else 0.005)
            name = f"{prefix}_{k:02d}_{j}"
            out.append((name, parent, tuple(p), tuple(q), j < 3))
            parent, p = name, q
    return out


def hang(part, prefix, cut, drop, share=0.72):
    """Hand the part's vertices below `cut` over to the hem chains (fully by cut - drop). A vented part
    (part.vent) hangs each tail from its own side: the centre back chain's share goes to the chain beside it."""
    v = part.v
    t = np.clip((cut - v[:, 2]) / max(drop, 1e-3), 0.0, 1.0)
    k = share * M.smooth(t * 1.15) * (t > 0.02)
    a = np.arctan2(v[:, 0], -v[:, 1]) % (2 * np.pi)
    f = a / (2 * np.pi) * CLOTH_CHAINS
    k0 = np.floor(f).astype(int) % CLOTH_CHAINS
    wa = 1.0 - (f - np.floor(f))
    seg2 = M.smooth((t - 0.25) / 0.5)
    part.w = {b: w * (1.0 - k) for b, w in part.w.items()}
    for c in range(CLOTH_CHAINS):
        wk = np.where(k0 == c, wa, 0.0) + np.where((k0 + 1) % CLOTH_CHAINS == c, 1.0 - wa, 0.0)
        for j, ws in ((1, 1.0 - seg2), (2, seg2)):
            w = k * wk * ws
            if w.max() > 1e-4:
                part.w[f"{prefix}_{c:02d}_{j}"] = w
    if getattr(part, "vent", False):
        back = CLOTH_CHAINS // 2
        for j in (1, 2):
            w = part.w.pop(f"{prefix}_{back:02d}_{j}", None)
            if w is None:
                continue
            for c, m in ((back - 1, v[:, 0] > 0), (back + 1, v[:, 0] <= 0)):
                key = f"{prefix}_{c:02d}_{j}"
                part.w[key] = part.w.get(key, 0.0) + w * m
    return part


class Kit:
    """What a character's garments are cut with: its body, texture atlas and material names."""

    def __init__(self, body, key, mats, texture=2048, fine=1.0):
        self.body = body
        self.key = key
        self.mats = mats                                  # {"cloth": name, "tint": name or None, "skin": name}
        self.atlas = {"cloth": P.Atlas(texture, 256), "tint": P.Atlas(texture // 2, 256) if mats.get("tint") else None}
        self.fine = fine                                  # mesh density of the shells (folds need vertices)
        self.parts = []
        self.jobs = []
        self.cloth_prefixes = set()
        # visible skin: torso from this height up, arm / leg intervals
        self.skin = dict(torso=0.80, arms=[(0.09, S.WRIST_X)], legs=[(S.ANKLE, 0.90)], hands=True)

    def add(self, part, color, slot="cloth", cells=(1, 1), finish=None, **style):
        """finish: "metal" | "leather" - a small hard part shaded by its surface direction (paint.finish)."""
        if finish and not style:
            part.uv = _facing_uv(part)
            style = {"_finish": finish}
        slot = slot if self.atlas[slot] is not None else "cloth"
        # painted when the kit is saved (pack()): only then is it known how much room every part can have
        self.jobs.append((part, color, slot, cells, style))
        part.mat = self.mats[slot]
        part.face_mat = None
        self.parts.append(part)
        return part

    def pack(self):
        """Paint every part into its atlas, at twice the cell resolution when everything fits."""
        jobs, self.jobs = self.jobs, []
        for slot in {j[2] for j in jobs}:
            mine = [j for j in jobs if j[2] == slot]
            order = sorted(range(len(mine)), key=lambda i: -(mine[i][3][0] * mine[i][3][1]) if mine[i][4] else 1)
            src = self.atlas[slot]
            # painted alike (the left and the right of a pair): one place for both
            first, same = {}, {}
            for i in order:
                if mine[i][4] and "_finish" not in mine[i][4]:
                    k = pickle.dumps((np.round(mine[i][1], 5).tolist(), mine[i][3], sorted(mine[i][4].items(), key=lambda q: q[0])), protocol=4)
                    same[i] = first.setdefault(hashlib.md5(k).digest(), i)
            for scale, small in ((4, 4), (2, 2), (2, 1), (1, 1)):             # small: the scale of single-cell parts
                atlas = P.Atlas(src.size, src.cell)
                try:
                    rects = {}
                    for i in order:
                        if same.get(i) == i:
                            k = scale if mine[i][3][0] * mine[i][3][1] > 1 else small
                            rects[i] = atlas.alloc(mine[i][3][0] * k, mine[i][3][1] * k)
                    rects.update({i: rects[k] for i, k in same.items()})
                    for i in order:
                        if not mine[i][4]:
                            rects[i] = atlas.swatch(mine[i][1])
                        elif "_finish" in mine[i][4]:
                            rects[i] = atlas.finish(mine[i][1], mine[i][4]["_finish"])
                except ValueError:
                    if (scale, small) == (1, 1):
                        raise
                    continue
                break
            self.atlas[slot] = atlas
            for i, (part, color, _, _, style) in enumerate(mine):
                if "_finish" in style:
                    part.uv = atlas.uv(rects[i], part.uv)
                elif style:
                    if same[i] == i:
                        atlas.paint(rects[i], color, **style)
                    part.uv = atlas.uv(rects[i], part.uv)
                else:
                    part.uv = atlas.uv(rects[i], np.full((len(part.v), 2), 0.5), inset=8.0)

    def cover_arms(self, x0, x1):
        out = []
        for a, b in self.skin["arms"]:
            if x1 <= a or x0 >= b:
                out.append((a, b))
                continue
            if x0 > a + 0.02:
                out.append((a, x0))
            if x1 < b - 0.02:
                out.append((x1, b))
        self.skin["arms"] = out

    def cover_legs(self, z0, z1):
        out = []
        for a, b in self.skin["legs"]:
            if z1 <= a or z0 >= b:
                out.append((a, b))
                continue
            if z0 > a + 0.02:
                out.append((a, z0))
            if z1 < b - 0.02:
                out.append((z1, b))
        self.skin["legs"] = out

    def wear(self, garments):
        for kind, params in garments:
            GARMENTS[kind](self, **params)
        return self.parts

    def save(self, tex_dir, tex_rel):
        """Write the atlases; -> {material name: palette spec}."""
        import os
        self.pack()
        specs = {}
        for slot, atlas in self.atlas.items():
            if atlas is None:
                continue
            name = self.mats[slot]
            rel = f"{tex_rel}/T_{name[2:]}"
            atlas.save(os.path.join(tex_dir, rel + ".png"))
            specs[name] = dict(kind="toon", color=(1.0, 1.0, 1.0), rough=0.85, fill=0.5, base=rel, gloss=True)
        return specs


def _facing_uv(part):
    """UVs for paint.finish(): the vertex's direction, nudged by its place on the part so flat faces still carry a
    gradient."""
    n = M.vertex_normals(part.v, part.f)
    lo, hi = part.v.min(0), part.v.max(0)
    q = (part.v - 0.5 * (lo + hi)) / np.maximum(0.5 * (hi - lo), 1e-6)
    return np.clip(np.stack([0.5 + 0.30 * n[:, 0] + 0.18 * q[:, 0], 0.5 + 0.26 * n[:, 2] + 0.22 * q[:, 2]], axis=1), 0.02, 0.98)


# --------------------------------------------------------------------------- painted tailoring
# What a texture artist adds to a garment (paint._detail): seams, plackets, pockets, lapels, fold hints at the
# joints and soft ambient shade under collars and arms. Built here because only the garment knows where its
# waist, elbow or knee sits in its own UVs.
def _perim(ring):
    r = np.asarray(ring, np.float64)
    return float(np.linalg.norm(np.diff(np.concatenate([r, r[:1]]), axis=0), axis=1).sum())


def _seed(kit, what):
    import zlib
    return zlib.crc32(f"{kit.key}/{what}".encode())


def _top_folds(kit, hem, neck, ease, opened, g0, dims, amount=1.0):
    """Fold field of a top's body: pulls from the armpits towards the chest and shoulder blades, compression at the
    waist, flutes in whatever hangs below the hips."""
    H = neck - hem
    two_pi = 2 * np.pi
    f = F.Folds(dims, wrap=not opened, seed=_seed(kit, f"top{hem:.2f}{ease:.3f}"))
    uu = (lambda th: (th - g0) / (two_pi - 2 * g0)) if opened else (lambda th: (th % two_pi) / two_pi)
    vz = lambda z: (z - hem) / H
    a = 0.0052 * amount * min(1.0, 0.45 + ease / 0.018)          # tight clothes crease finely, loose ones deeply
    for sgn, th0 in ((1.0, 0.5 * np.pi), (-1.0, 1.5 * np.pi)):
        fr, bk = lambda d: uu(th0 - sgn * d), lambda d: uu(th0 + sgn * d)
        # from under the arm: to the front and to the back
        f.ridge(fr(0.10), vz(1.255), fr(0.72), vz(1.300), a, 0.012, bow=0.012 * sgn)
        f.ridge(fr(0.12), vz(1.225), fr(0.62), vz(1.238), a * 0.8, 0.011, bow=0.010 * sgn)
        f.ridge(bk(0.10), vz(1.250), bk(0.80), vz(1.310), a * 0.9, 0.014, bow=0.012 * -sgn)
        if hem < 1.02:
            # the waist: cloth stacks up at the sides and runs out towards the front and the small of the back
            f.rings(uu(th0), vz(1.075), span=0.20, n=2, gap=0.040, amp=a * 1.05, width=0.017, tilt=0.42 * sgn)
            f.ridge(fr(0.25), vz(1.120), fr(0.95), vz(1.052), a * 0.75, 0.012, bow=0.010)
            if hem >= 0.80:
                f.ridge(bk(0.25), vz(1.115), bk(0.95), vz(1.060), a * 0.75, 0.013, bow=0.010)
    if hem < 0.86:
        # what hangs below the hips falls in flutes, open at the hem
        top = min(0.95, vz(1.02))
        n = 9 if hem < 0.7 else 7
        us = [uu(t) for t in np.linspace(0.75, two_pi - 0.75, n) if abs(t - np.pi) > 0.25]
        f.hang(us=us, amp=0.0085 * amount, v1=top, width=0.034)
    return f


def _sleeve_folds(kit, x0, x1, ease, dims, amount=1.0):
    """u: 0 front, 0.25 top (outer side of a hanging arm), 0.5 back, 0.75 underside; v = 1 at the shoulder."""
    L = x1 - x0
    vx = lambda x: 1.0 - (x - x0) / L
    f = F.Folds(dims, wrap=True, seed=_seed(kit, "sleeve"), keep=0.010)
    a = 0.0050 * amount * min(1.15, 0.45 + ease / 0.014)
    f.ridge(0.80, vx(0.190), 1.12, vx(0.235), a, 0.012, bow=0.010)
    f.ridge(0.70, vx(0.195), 0.40, vx(0.250), a, 0.012, bow=0.010)
    if x1 > 0.32:
        f.ridge(0.86, vx(0.235), 1.26, vx(0.325), a * 0.9, 0.013, bow=0.012)
        f.ridge(0.64, vx(0.250), 0.30, vx(0.330), a * 0.8, 0.013, bow=0.012)
    if x1 > S.ELBOW_X + 0.04:
        f.rings(0.0, vx(S.ELBOW_X), span=0.52, n=3, gap=0.034, amp=a * 1.3, width=0.017, tilt=0.28)
        f.rings(0.5, vx(S.ELBOW_X + 0.012), span=0.34, n=2, gap=0.036, amp=a * 0.8, width=0.016, tilt=0.24)
    if x1 > S.WRIST_X - 0.06:
        f.rings(0.10, vx(x1 - 0.085), span=0.50, n=2, gap=0.032, amp=a * 1.1, width=0.016, tilt=0.30)
        f.rings(0.62, vx(x1 - 0.070), span=0.44, n=1, gap=0.026, amp=a, width=0.016, tilt=0.26)
    return f


def _leg_folds(kit, hem, top_z, ease, dims, amount=1.0):
    """u: 0 outer side, 0.25 front, 0.5 inner side, 0.75 back; v = 1 at the top."""
    H = top_z - hem
    vz = lambda z: (z - hem) / H
    f = F.Folds(dims, wrap=True, seed=_seed(kit, "leg"), keep=0.012)
    a = 0.0052 * amount * min(1.15, 0.45 + ease / 0.016)
    j = np.random.default_rng(_seed(kit, "leg")).uniform(-1.0, 1.0, 16)      # everybody's cloth falls a little differently
    # a fan of pulls out of the crotch: long and strong at the top, thinner and steeper below it
    f.ridge(0.47, vz(0.808), 0.17 + 0.03 * j[0], vz(0.742), a * 1.05, 0.013, bow=-0.003)
    f.ridge(0.48, vz(0.792), 0.25 + 0.03 * j[1], vz(0.668), a * 0.85, 0.011, bow=-0.005)
    f.ridge(0.50, vz(0.775), 0.38, vz(0.610 + 0.02 * j[2]), a * 0.60, 0.010, bow=-0.003)
    f.ridge(0.55, vz(0.800), 0.86, vz(0.770), a * 0.9, 0.014, bow=0.012)         # under the seat
    if hem < S.KNEE - 0.08:
        K = S.KNEE
        # the cloth hangs from the outside of the hip across the thigh to the inside of the knee
        f.ridge(0.05, vz(0.735), 0.25 + 0.03 * j[3], vz(K + 0.075), a * 0.62, 0.017, bow=0.008)
        # behind the knee it is squeezed, in front it is pulled: short folds run out of the inner side and die on the shin
        f.rings(0.75, vz(K + 0.005), span=0.40, n=4, gap=0.022, amp=a * 1.2, width=0.011, tilt=0.20)
        f.ridge(0.50, vz(K + 0.045), 0.25, vz(K + 0.030 + 0.006 * j[4]), a * 0.80, 0.010, bow=0.004)
        f.ridge(0.50, vz(K + 0.010), 0.17, vz(K - 0.030), a * 1.10, 0.012, bow=0.005)
        f.ridge(0.49, vz(K - 0.022), 0.24, vz(K - 0.095 + 0.01 * j[5]), a * 0.80, 0.011, bow=0.004)
        f.ridge(0.98, vz(K - 0.010), 0.12, vz(K - 0.060), a * 0.70, 0.010, bow=-0.004)
        f.ridge(0.33, vz(K - 0.070), 0.21 + 0.02 * j[6], vz(max(hem + 0.09, K - 0.27)), a * 0.55, 0.013, bow=0.006)
    if 0.12 < hem < S.KNEE - 0.08:
        # tucked into a boot (its top is 10 cm above the hem): the cloth piles up over the edge
        z = hem + 0.10
        for u, dz, half, k in ((0.20, 0.014, 0.17, 1.35), (0.36, 0.030, 0.13, 1.10), (0.10, 0.044, 0.12, 0.85), (0.72, 0.016, 0.20, 1.30), (0.60, 0.036, 0.14, 0.95)):
            f.ridge(u - half, vz(z + dz + 0.010), u + half, vz(z + dz - 0.006), a * k, 0.010, bow=0.009)
    elif hem < 0.20:
        for u, dz, half, k in ((0.24, 0.026, 0.20, 1.20), (0.12, 0.052, 0.13, 0.90), (0.38, 0.074, 0.12, 0.75), (0.74, 0.030, 0.20, 1.20), (0.62, 0.062, 0.14, 0.90)):
            f.ridge(u - half, vz(hem + dz + 0.012), u + half, vz(hem + dz - 0.008), a * k, 0.012, bow=0.010)
    return f


def _tailored(base, extra):
    """A style dict with tailoring merged in: list keys concatenate, 'shade' merges, the rest is set once."""
    out = dict(base or {})
    for k, val in extra.items():
        if val is None:
            continue
        if k == "shade":
            sh = dict(val)
            old = out.get("shade") or {}
            for kk, vv in old.items():
                sh[kk] = (list(sh.get(kk, ())) + list(vv)) if kk in ("spots", "under") else vv
            out["shade"] = sh
        elif isinstance(val, list):
            out[k] = list(out.get(k, ())) + val
        else:
            out.setdefault(k, val)
    return out


def _top_tailoring(kit, hem, neck, ease, opened, g0, detail):
    """Painted tailoring of a top's body. detail: dict(placket, zip, buttons, pockets, yoke, panels, back_seam,
    lapel, ribs, plain) - see top()."""
    b = kit.body
    H = neck - hem
    zm = min(max(0.5 * (hem + neck), 0.9), 1.3)
    W = _perim(b.torso_ring(zm, ease, n=48))
    two_pi = 2 * np.pi

    def uu(th):
        return (th - g0) / (two_pi - 2 * g0) if opened else (th % two_pi) / two_pi

    def vz(z):
        return (z - hem) / H

    def th_x(x, z):
        """Azimuth of the front point x metres left of the centre at height z."""
        th = np.linspace(-1.35, 1.35, 61)
        ring = b.torso_ring(float(min(z, 1.40)), ease, theta=th)
        return float(np.interp(x, ring[:, 0], th))

    side_l, side_r = uu(np.pi / 2), uu(3 * np.pi / 2)
    d = detail or {}
    st = dict(dims=(W, H), wrap=not opened)
    if d.get("plain"):
        return st
    shade = dict(top=(0.045, 0.34), spots=[], under=[])
    if hem < 1.20:
        for u in (side_l, side_r):
            shade["spots"].append((u, vz(1.285), 0.030, 0.075, 0.42))             # under the arms
    if hem < 0.93:
        shade["bottom"] = (0.5 * min(0.30, 0.95 - hem) + 0.04, 0.16)
    st["shade"] = shade
    seams = [("u", side_l, 0.0, vz(1.27)), ("u", side_r, 0.0, vz(1.27))]
    folds, lines, stitch, dots, pockets = [], [], [], [], []
    if hem < 1.0:                                           # waist creases pulling towards the side seams
        zw = 1.075
        for u, sgn in ((uu(np.pi / 2 - 0.42), 1.0), (uu(3 * np.pi / 2 + 0.42), -1.0)):
            folds.append(dict(u=u, v=vz(zw), len=0.070, n=2, gap=0.019, tilt=0.30 * sgn, s=0.5, thick=0.0026))
        for u, sgn in ((uu(np.pi - 0.5), -1.0), (uu(np.pi + 0.5), 1.0)) if hem >= 0.80 else ():
            # (a coat hangs straight down the back from the shoulder blades: no creases at its waist)
            folds.append(dict(u=u, v=vz(zw + 0.01), len=0.055, n=2, gap=0.022, tilt=0.22 * sgn, s=0.4, thick=0.0024))
    stitch.append(("v", 0.011 / H, None, None))
    if opened:
        v_top = vz((d["lapel"].get("z", 1.16) if isinstance(d.get("lapel"), dict) else 1.16)) if d.get("lapel") else 1.0
        stitch += [("u", 0.011 / W, 0.0, v_top), ("u", 1.0 - 0.011 / W, 0.0, v_top)]
    if d.get("back_seam") or hem < 0.80:
        seams.append(("u", uu(np.pi), 0.0, vz(1.36)))
    if d.get("yoke"):
        zy = d["yoke"] if isinstance(d["yoke"], float) else 1.325
        lines += [(uu(np.pi - 1.25), vz(zy + 0.012), uu(np.pi), vz(zy - 0.008)),
                  (uu(np.pi), vz(zy - 0.008), uu(np.pi + 1.25), vz(zy + 0.012))]
    if d.get("panels"):                                     # princess seams front and back
        z1 = 1.30
        for th in (0.50, two_pi - 0.50, np.pi - 0.55, np.pi + 0.55):
            seams.append(("u", uu(th), 0.0, vz(z1)))
    pk = d.get("placket")
    if pk and not opened:                                   # button band down the closed front
        w = pk.get("w", 0.030)
        z1 = pk.get("z1", neck)
        st.setdefault("blocks", [])
        if pk.get("color") is not None:
            st["blocks"] = [(-0.5 * w / W, 0.5 * w / W, 0.0, vz(z1), pk["color"])]
        seams += [("u", 0.5 * w / W, 0.0, vz(z1)), ("u", 1.0 - 0.5 * w / W, 0.0, vz(z1))]
        n = pk.get("buttons", 0)
        if n:
            for z in np.linspace(pk.get("z0", hem + 0.05), pk.get("z_top", neck - 0.05), n):
                dots.append((0.0, vz(z), pk.get("r", 0.0055), pk.get("button", (0.92, 0.92, 0.90))))
    if d.get("zip") and not opened:
        seams.append(("u", 0.0, 0.0, 1.0))
        stitch += [("u", 0.007 / W, 0.0, 1.0), ("u", 1.0 - 0.007 / W, 0.0, 1.0)]
    bt = d.get("buttons")
    if bt and opened:                                       # buttons on the left front of an open jacket
        for z in np.linspace(bt.get("z0", 1.04), bt.get("z1", 1.14), bt.get("n", 2)):
            dots.append((uu(th_x(bt.get("x", 0.045), z)), vz(z), bt.get("r", 0.0065), bt.get("color", (0.85, 0.70, 0.30))))
    for name in d.get("pockets", ()):
        if name in ("chest", "chest_r"):
            sx = 1.0 if name == "chest" else -1.0
            z = 1.262
            u = uu(th_x(sx * 0.064, z)) if sx > 0 else uu(two_pi + th_x(sx * 0.064, z))
            pockets.append(dict(u=u, v=vz(z), w=0.066, h=0.070, kind=d.get("chest_kind", "patch")))
        elif name in ("hip", "flap", "welt"):
            z = d.get("pocket_z", max(hem + 0.085, 0.925))
            for sx in (1.0, -1.0):
                th = th_x(sx * d.get("pocket_x", 0.082), z)
                u = uu(th) if sx > 0 else uu(two_pi + th)
                pockets.append(dict(u=u, v=vz(z), w=0.092, h=0.085 if name != "welt" else 0.0,
                                    kind={"hip": "patch"}.get(name, name), button=d.get("pocket_button"),
                                    tilt=-0.10 * sx if name == "welt" else 0.0))
    if d.get("lapel") and opened:
        lp = dict(d["lapel"]) if isinstance(d["lapel"], dict) else {}
        zb = lp.pop("z", 1.16)
        st["lapel"] = dict(dict(v0=vz(zb), w=0.050, notch=vz(1.315)), **lp)
    if d.get("ribs"):
        st["ribs"] = dict(n=int(W / 0.011), v1=d["ribs"] / H, depth=0.30)
    st.update(seams=seams, creases=folds, lines=lines, stitch=stitch, dots=dots, pockets=pockets)
    return st


def _sleeve_tailoring(kit, x0, x1, ease, rolled=False):
    b = kit.body
    L = x1 - x0
    W = _perim(b.arm_ring(min(0.5 * (x0 + x1), 0.40), ease))

    def vx(x):
        return 1.0 - (x - x0) / L

    st = dict(dims=(W, L), wrap=True, seams=[("u", 0.75, 0.0, 1.0)], creases=[], stitch=[("v", 0.014 / L, None, None)],
              shade=dict(spots=[(0.75, vx(0.205), 0.030, 0.070, 0.42)], bottom=(0.03, 0.10)))
    if x1 > S.SHOULDER_X + 0.05:
        st["seams"].append(("v", vx(S.SHOULDER_X - 0.012), None, None))        # armhole seam
    if x1 > S.ELBOW_X + 0.04:
        ve = vx(S.ELBOW_X)
        st["creases"] += [dict(u=0.0, v=ve, len=0.070, n=3, gap=0.015, fan=0.9, s=0.70),
                        dict(u=0.5, v=ve - 0.02 / L, len=0.040, n=2, gap=0.016, s=0.45),
                        dict(u=0.92, v=vx(0.60), len=0.050, n=2, gap=0.014, tilt=0.25, s=0.5)]
        st["shade"]["spots"].append((0.0, ve, 0.022, 0.035, 0.22))
    elif rolled:
        st["creases"].append(dict(u=0.0, v=0.16, len=0.06, n=2, gap=0.012, s=0.5))
    return st


def _leg_tailoring(kit, hem, top_z, ease, crease=True):
    b = kit.body
    H = top_z - hem
    W = _perim(b.leg_ring(max(hem, 0.5), ease))

    def vz(z):
        return (z - hem) / H

    st = dict(dims=(W, H), wrap=True, seams=[("u", 0.0, 0.0, 1.0), ("u", 0.5, 0.0, 1.0)], creases=[], lines=[],
              stitch=[("v", 0.016 / H, None, None)],
              shade=dict(top=(0.05, 0.22), spots=[(0.5, vz(0.82), 0.040, 0.10, 0.34)], bottom=(0.05, 0.14)))
    if crease and hem < 0.40:
        st["lines"].append((0.25, vz(hem + 0.02), 0.25, vz(0.80)))
    if hem < S.KNEE - 0.08:
        st["creases"] += [dict(u=0.75, v=vz(S.KNEE), len=0.085, n=3, gap=0.017, curve=0.25, s=0.75),
                        dict(u=0.25, v=vz(S.KNEE + 0.035), len=0.055, n=2, gap=0.022, curve=-0.3, s=0.42),
                        dict(u=0.30, v=vz(0.835), len=0.075, n=2, gap=0.024, tilt=-0.45, s=0.5)]
    if hem < 0.20:
        st["creases"] += [dict(u=0.22, v=vz(hem + 0.060), len=0.085, n=2, gap=0.020, tilt=0.12, s=0.65),
                        dict(u=0.70, v=vz(hem + 0.075), len=0.070, n=2, gap=0.022, tilt=-0.15, s=0.55)]
    return st


def _hip_tailoring(kit, z0, waist, ease, pockets=True):
    b = kit.body
    H = waist - z0
    W = _perim(b.torso_ring(0.95, ease, n=48))

    def vz(z):
        return (z - z0) / H

    def ux(x, z=0.98):
        th = np.linspace(-1.35, 1.35, 61)
        ring = b.torso_ring(z, ease, theta=th)
        return (float(np.interp(x, ring[:, 0], th)) / (2 * np.pi)) % 1.0

    band = vz(waist - 0.034)
    st = dict(dims=(W, H), wrap=True, seams=[("v", band, None, None), ("u", 0.0, 0.0, band), ("u", 0.5, 0.0, band),
                                             ("u", 0.25, 0.0, band), ("u", 0.75, 0.0, band)],
              lines=[], pockets=[], stitch=[], shade=dict(top=(0.03, 0.30)))
    uf = ux(0.024)
    st["lines"] += [(uf, band, uf, vz(z0 + 0.075)), (uf, vz(z0 + 0.075), 0.0, vz(z0 + 0.045))]       # fly
    for x in (0.062, -0.062):                                # belt loops
        st["pockets"].append(dict(u=ux(x), v=vz(waist - 0.017), w=0.011, h=0.036))
    for u in (0.25, 0.75, 0.5 - 0.085 / W, 0.5 + 0.085 / W):
        st["pockets"].append(dict(u=u, v=vz(waist - 0.017), w=0.011, h=0.036))
    if pockets:
        for sx in (1.0, -1.0):                               # slanted front pockets, welted back pockets
            st["lines"].append((ux(sx * 0.070), band, 0.25 if sx > 0 else 0.75, vz(waist - 0.125)) if sx > 0 else
                               (0.75, vz(waist - 0.125), ux(sx * 0.070), band))
            st["pockets"].append(dict(u=0.5 + sx * 0.080 / W, v=vz(waist - 0.085), w=0.085, kind="welt"))
    return st


# --------------------------------------------------------------------------- shells
def _torso_shell(kit, name, z0, z1, ease, n=44, gap=None, flare=0.0, rows=None, front=0.0, back=0.0,
                 waist=0.0, top_in=0.0, cap0=False, hem_front=None, drape=0.0, vent=None, clear=0.0):
    """Shell round the torso from z0 (hem) to z1. ease: m, or fn(z). gap: front opening half angle (rad) or
    fn(z); flare: extra ease at the hem fading over 0.2 m; waist: cinch at the waist; top_in: pull the top
    ring towards the neck (shoulder seam); hem_front: a cut-away hem - the front ends at this height and the
    hem sweeps down to z0 round the sides to the back (tails); drape: the shell hangs like cloth instead of
    following every hollow of the body - see _drape() (the value is how far it may still taper inwards
    per metre of fall); vent: (z, spread) - a centre back vent from the hem up to z, the two tails parting
    by `spread` radians each at the hem (open shells only); clear: the shell stands at least this far
    outside everything already worn on the torso (_clear_inner) - it tents over belts, pouches and skirts."""
    b = kit.body
    if vent and gap is not None and n % 2 == 0:
        n += 1                                          # a column on the centre back line to split at
    rows = rows or max(5, int((z1 - z0) / 0.020 * kit.fine))
    n = int(round(n * kit.fine / 2)) * 2 + n % 2
    opened = gap is not None

    def ring(z, z_hem, th):
        e = ease(z) if callable(ease) else ease
        e = e + flare * (1.0 - M.smooth((z - z_hem) / 0.20))
        e = e - waist * math.exp(-((z - 1.04) / 0.07) ** 2)
        if z > 1.375:                                   # above the shoulder line: keep the collar opening wide
            e = e + (z - 1.375) * 0.9 - top_in
        return b.torso_ring(min(z, 1.405), e, theta=th, front=front, back=back) * (1, 1, 0) + (0, 0, z)

    rings = []
    # rows close up towards the shoulders, where the shell turns in to the neck
    ts = np.linspace(0.0, 1.0, rows)
    ts = 1.0 - (1.0 - ts) ** 1.45 if z1 > 1.30 and z1 - z0 > 0.2 else ts
    for t in ts:
        z = z0 + (z1 - z0) * t
        g = (gap(z) if callable(gap) else gap) if opened else 0.0
        th = np.linspace(g, 2 * np.pi - g, n) if opened else np.linspace(0.0, 2 * np.pi, n, endpoint=False)
        if hem_front is None:
            rings.append(ring(z, z0, th))
            continue
        # every column runs from its own hem height to the top: high at the front, z0 at the back
        off = np.abs(((th + np.pi) % (2 * np.pi)) - np.pi)          # 0 front .. pi back
        zh = hem_front + (z0 - hem_front) * M.smooth((off - 1.10) / 1.25)
        zc = zh + (z1 - zh) * t
        row = np.empty((n, 3))
        for c in range(n):
            row[c] = ring(zc[c], zh[c], th[c:c + 1])[0]
        rings.append(row)
    rings = np.array(rings)
    if clear:
        rings = _clear_inner(kit, rings, clear)
    if drape:
        th0 = np.linspace(gap(z0) if callable(gap) else gap, 2 * np.pi - (gap(z0) if callable(gap) else gap), n) \
            if opened else np.linspace(0.0, 2 * np.pi, n, endpoint=False)
        rings = _drape(b, rings, th0, drape, closed=not opened)
    if vent and opened:
        return _vented(b, name, rings, z0, *vent, vs=ts).weights(M.w_torso)
    p = M.loft(name, None, rings, closed=not opened, outline=1.0, cap0=cap0 and not opened, vs=ts)
    return p.weights(M.w_torso)


def _drape(b, rings, th, taper, closed, z_back=1.30, z_side=0.97):
    """Cloth hangs from where it rests instead of following the body into every hollow.

    rings: (rows, cols, 3), rows from the hem up. Per column, below its resting height (the shoulder blades
    at the back, z_back; the hips round the sides and front, z_side) the distance from the centre line may
    only shrink by `taper` per metre of fall - the coat drops straight from the shoulder blades over the
    small of the back onto the seat, and from the hips down rather than tucking back in under them. Across
    each ring the back bridges the spine's groove (a coat lies over it). A shell that follows the body into
    those hollows shades them as dark blotches under cel lighting."""
    R = rings.copy()
    # distances from one vertical axis (the hips' centre): cloth falls plumb, it does not follow the lean of
    # the body's centre line (measured from that, a "straight" back still tucks in under the shoulder blades)
    cy = np.full(R.shape[:2], b.centre_y(0.95))
    dx, dy = R[..., 0], R[..., 1] - cy
    r = np.hypot(dx, dy)
    ux, uy = dx / np.maximum(r, 1e-9), dy / np.maximum(r, 1e-9)
    back = M.smooth((-np.cos(th) - 0.15) / 0.55)                  # 0 at the sides and front .. 1 at the back
    # across: bridge hollows in each ring (only outwards, mostly at the back)
    k = np.array([0.25, 0.5, 0.25])
    for _ in range(3):
        rp = np.concatenate([r[:, -1:], r, r[:, :1]], axis=1) if closed else np.pad(r, ((0, 0), (1, 1)), mode="edge")
        blur = k[0] * rp[:, :-2] + k[1] * rp[:, 1:-1] + k[2] * rp[:, 2:]
        r = np.maximum(r, r + (blur - r) * back[None])
    # down: from the resting height to the hem, the radius never falls faster than `taper`
    z_rest = z_side + (z_back - z_side) * back
    for c in range(R.shape[1]):
        top = None
        for i in range(R.shape[0] - 1, -1, -1):
            z = R[i, c, 2]
            if z > z_rest[c]:
                continue
            if top is not None:
                r[i, c] = max(r[i, c], r[top, c] - taper * (R[top, c, 2] - z))
            top = i
    R[..., 0] = ux * r
    R[..., 1] = cy + uy * r
    return R


ARM_PARTS = ("sleeve", "band", "glove", "cuff", "pauldron")


def _clear_inner(kit, rings, clear, dz=0.010, nth=96):
    """Push a shell out over the parts already in the kit (inner layers: shirts, belts, deck boxes, straps,
    skirts): per height and azimuth the shell's distance from the centre line becomes at least the
    outermost inner vertex there + `clear`. The push is spread to the neighbouring bins and softened, so the
    cloth tents over a pouch instead of wrapping round it; with drape the tent then falls to the hem."""
    from scipy.ndimage import gaussian_filter, map_coordinates, maximum_filter
    b = kit.body
    inner = [p.v for p in kit.parts
             if len(p.v) and not getattr(p, "arm_space", p.name.startswith(ARM_PARTS))]
    if not inner:
        return rings
    V = np.concatenate(inner)
    z_lo, z_hi = float(rings[..., 2].min()) - 0.02, min(float(rings[..., 2].max()), 1.36)
    V = V[(V[:, 2] > z_lo) & (V[:, 2] < z_hi)]
    if not len(V):
        return rings
    nz = int((z_hi - z_lo) / dz) + 1

    def polar(P):
        cy = np.interp(P[..., 2], zz, cyz)
        dx, dy = P[..., 0], P[..., 1] - cy
        return np.hypot(dx, dy), np.arctan2(dx, -dy) % (2 * np.pi)

    zz = np.linspace(z_lo, z_hi, nz)
    cyz = np.array([b.centre_y(float(q)) for q in zz])
    r_in, t_in = polar(V)
    iz = np.clip(((V[:, 2] - z_lo) / dz).astype(int), 0, nz - 1)
    it = (t_in / (2 * np.pi) * nth).astype(int) % nth
    need = np.zeros((nz, nth))
    np.maximum.at(need, (iz, it), r_in + clear)
    R = rings.copy()
    r, th = polar(R)
    # the shell's own distance on the same grid, the push it needs there, spread and rounded into one smooth tent
    # (a push sampled per bin steps along the pouch's edges, and every step shows as a ragged ink line)
    own = np.full((nz, nth), np.nan)
    jz = np.clip(((R[..., 2] - z_lo) / dz).astype(int), 0, nz - 1)
    jt = (th / (2 * np.pi) * nth).astype(int) % nth
    np.fmin.at(own, (jz, jt), r)
    push = np.where(need > 0, need - np.where(np.isnan(own), np.inf, own), 0.0)
    push = np.maximum(maximum_filter(push, size=(3, 3), mode=("nearest", "wrap")), 0.0)
    if not push.any():
        return rings
    tent = gaussian_filter(maximum_filter(push, size=(9, 9), mode=("nearest", "wrap")), 2.4, mode=("nearest", "wrap"))
    push = map_coordinates(np.pad(tent, ((0, 0), (2, 2)), mode="wrap"),
                           [np.clip((R[..., 2] - z_lo) / dz - 0.5, 0, nz - 1), th / (2 * np.pi) * nth + 1.5], order=1, mode="nearest")
    k = (r + push) / np.maximum(r, 1e-9)
    cy = np.interp(R[..., 2], zz, cyz)
    R[..., 0] *= k
    R[..., 1] = cy + (R[..., 1] - cy) * k
    return R


def _vented(b, name, rings, z_hem, z_vent, spread, vs=None):
    """An open shell split down the centre back below z_vent into two tails (a tailcoat's vent): one part of
    two lofts whose UVs stay continuous (u 0..0.5 | 0.5..1), the tails turned apart round the body's centre
    line by up to `spread` rad at the hem - fading over the 5 columns next to the split, so the cut stays
    a clean line."""
    R = rings.copy()
    rows, n = R.shape[:2]
    mid = n // 2
    z = R[..., 2]
    cy = np.array([[b.centre_y(float(q)) for q in row] for row in z])
    dx, dy = R[..., 0], R[..., 1] - cy
    r, th = np.hypot(dx, dy), np.arctan2(dx, -dy)
    open_ = spread * M.smooth((z_vent - z) / max(z_vent - z_hem, 1e-3))      # 0 above the vent .. spread
    near = np.clip(1.0 - np.abs(np.arange(n) - mid) / 5.0, 0.0, 1.0) ** 1.5      # 1 at the split
    halves = []
    for cols, sgn, uv in ((slice(0, mid + 1), -1.0, (0.0, 0.5)), (slice(mid, n), 1.0, (0.5, 1.0))):
        t = th[:, cols] + sgn * open_[:, cols] * near[None, cols]
        H = np.stack([r[:, cols] * np.sin(t), cy[:, cols] - r[:, cols] * np.cos(t), z[:, cols]], axis=-1)
        halves.append(M.loft(name, None, H, closed=False, outline=1.0, uv=(uv[0], uv[1], 0.0, 1.0), vs=vs))
    p = M.merge(name, halves)
    p.vent = True
    return p


def _sleeve(kit, name, side, x0, x1, ease, n=14, cuff=0.0, puff=0.0, bell=0.0):
    b = kit.body
    s = 1.0 if side == "l" else -1.0
    xs = np.linspace(x0, x1, max(4, int((x1 - x0) / 0.024 * kit.fine)))
    n = int(round(max(n, 18) * (0.4 + 0.6 * kit.fine) / 2)) * 2
    rings = []
    for x in xs:
        t = (x - x0) / max(x1 - x0, 1e-6)
        e = (ease(x) if callable(ease) else ease) + puff * math.sin(min(1.0, t * 2.2) * math.pi) ** 2 \
            + bell * t ** 2.5 + cuff * M.smooth((t - 0.86) / 0.08)
        rings.append(b.arm_ring(x, e, n=n, side=s))
    return M.loft(name, None, np.array(rings), closed=True, vs=np.linspace(1.0, 0.0, len(xs))).weights(M.w_arm(side))


def _leg_shell(kit, name, side, z0, z1, ease, n=16, flare=0.0, cuff=0.0, taper=0.0):
    b = kit.body
    s = 1.0 if side == "l" else -1.0
    zs = np.linspace(z1, z0, max(4, int((z1 - z0) / 0.026 * kit.fine)))
    n = int(round(max(n, 24) * (0.5 + 0.5 * kit.fine) / 2)) * 2
    rings = []
    for z in zs:
        t = (z1 - z) / max(z1 - z0, 1e-6)
        e = (ease(z) if callable(ease) else ease) + flare * t ** 2 + cuff * M.smooth((t - 0.90) / 0.06)
        if taper:
            e = e * (1.0 - taper * M.smooth((S.KNEE + 0.12 - z) / 0.30))
        rings.append(b.leg_ring(z, e, n=n, side=s))
    p = M.loft(name, None, np.array(rings), closed=True, vs=np.linspace(1.0, 0.0, len(zs)))
    return p.weights(M.w_leg(side))


def _box(name, centre, size, rot_z=0.0):
    c = np.asarray(centre, np.float64)
    hx, hy, hz = np.asarray(size, np.float64) / 2
    ca, sa = math.cos(rot_z), math.sin(rot_z)
    ax, ay = np.array([ca, sa, 0.0]), np.array([-sa, ca, 0.0])
    rings = [M.ring(c + (0, 0, z), ax, ay, hx * k, hy * k, 12, power=5.0) for z, k in
             ((-hz, 0.82), (-hz * 0.8, 1.0), (hz * 0.8, 1.0), (hz, 0.82))]
    return M.loft(name, None, np.array(rings), closed=True, cap0=True, cap1=True, outline=0.8)


# --------------------------------------------------------------------------- garments
def _with_folds(part, style, field):
    """Push the folds into the shell and hand the same field to its painter."""
    # (the paint shows the full fold, the shell two thirds of it: at full depth the creases under the arms
    # turn the coat's outline into a saw)
    field.push(part, 0.65)
    style = dict(style or {}, relief=field)
    style.pop("creases", None)
    return part, style


def _over_layers(kit, P, reach, dz=0.012, nth=72):
    """Points (K, 3) on the torso moved outwards until they lie `reach` outside every garment already worn there."""
    b = kit.body
    inner = [p.v for p in kit.parts if len(p.v) >= 100 and not getattr(p, "arm_space", p.name.startswith(ARM_PARTS))
             and not p.name.startswith("collar")]
    if not inner:
        return P
    V = np.concatenate(inner)
    out = P.copy()
    cyv = np.interp(V[:, 2], np.linspace(0.8, 1.42, 63), [b.centre_y(q) for q in np.linspace(0.8, 1.42, 63)])
    rv, tv = np.hypot(V[:, 0], V[:, 1] - cyv), np.arctan2(V[:, 0], -(V[:, 1] - cyv))
    push = np.zeros(len(P))
    for i, q in enumerate(P):
        cy = b.centre_y(min(float(q[2]), 1.42))
        r, t = math.hypot(q[0], q[1] - cy), math.atan2(q[0], -(q[1] - cy))
        near = (np.abs(V[:, 2] - q[2]) < dz) & (np.abs((tv - t + np.pi) % (2 * np.pi) - np.pi) < np.pi / nth * 2.5)
        if near.any() and q[2] < 1.400:
            push[i] = max(0.0, float(rv[near].max()) + reach - r)
    for _ in range(4):
        push = np.maximum(push, np.convolve(np.pad(push, 2, mode="edge"), np.array([1, 2, 3, 2, 1]) / 9.0, mode="valid"))
    for i, q in enumerate(P):
        cy = b.centre_y(min(float(q[2]), 1.42))
        r = max(math.hypot(q[0], q[1] - cy), 1e-6)
        out[i, 0] = q[0] * (1.0 + push[i] / r)
        out[i, 1] = cy + (q[1] - cy) * (1.0 + push[i] / r)
    return out


def _over_shoulder(kit, P, reach, tall=1.30):
    """A run of points crossing the top of a shoulder, laid on the highest garment surface below each of them
    (straight up from the torso, clear of the neck) instead of bridging through the collar and the neck."""
    V = np.concatenate([p.v for p in kit.parts if not p.name.startswith(("collar", "strap", "glove", "bracer"))])
    V = V[V[:, 2] > tall]
    out = P.copy()
    sx = np.sign(P[len(P) // 2, 0]) or 1.0
    u = np.linspace(0.0, 1.0, len(P))
    mid = np.sin(u * np.pi)
    out[:, 0] = sx * np.maximum(np.abs(P[:, 0]), (kit.body.neck_r + 0.034) * mid)
    for i in range(1, len(P) - 1):
        d = np.hypot(V[:, 0] - out[i, 0], V[:, 1] - out[i, 1])
        near = d < 0.016
        if near.any():
            out[i, 2] = float(np.quantile(V[near, 2], 0.95)) + reach
    z = out[:, 2].copy()
    for _ in range(3):
        z[1:-1] = np.maximum(z[1:-1] * 0.5 + (z[:-2] + z[2:]) * 0.25, z[1:-1] - 0.002)
    out[:, 2] = z
    return out


def top(kit, color, hem=0.98, neck=1.392, ease=0.010, sleeves="long", open=0.0, v=0.0, flare=0.0, waist=0.0,
        slot="cloth", cuff=0.0, puff=0.0, bell=0.0, sleeve_to=None, sleeve_color=None, style=None,
        sleeve_style=None, thick=0.004, tail=None, front=0.0, cells=(2, 2), detail=None, hem_front=None,
        sleeve_sides=("l", "r"), drape=0.0, vent=None, clear=0.0, folds=1.0, bib=None):
    """Shirt / blouse / jacket / coat body with optional sleeves.
    open: front opening half angle in degrees (0 = closed); v: depth (m) of a V neckline below `neck`;
    tail: hem chains to hang the part below the hips from ("skirt" | "coattail"); hem_front: cut-away front
    (the hem rises to this height at the front and falls to `hem` at the back); sleeve_sides: ("l",) for a
    one-sleeved coat (the other side is cut like a vest armhole); drape: hang like cloth from the shoulder
    blades and hips (taper per metre, ~0.02 for a coat) rather than follow the body's hollows; vent: (z, spread)
    a centre back vent up to z whose tails part by `spread` rad each at the hem (open coats); clear: stand at
    least this far (m) outside every garment already worn on the torso (an outer layer: ~0.006);
    bib: only the front of it, this far (m) to either side - all that shows under a jacket;
    detail: painted tailoring on top of the automatic seams / fold hints / ambient shade (_top_tailoring):
    dict(placket=dict(w, buttons, color, button), zip=True, buttons=dict(n, z0, z1, x, color),
    pockets=("chest" | "chest_r" | "hip" | "flap" | "welt", ...), yoke=True, panels=True, back_seam=True,
    lapel=True | dict(z, w, color), ribs=<metres of ribbing at the hem>, plain=True); False: none at all."""
    g0 = math.radians(open)

    def gap(z):
        vv = M.smooth((z - (neck - v)) / max(v, 1e-3)) * 0.42 if v > 0 else 0.0
        return g0 + float(vv) + 1e-4

    p = _torso_shell(kit, "top", hem, neck, ease, gap=gap if (open > 0 or v > 0) else None, flare=flare,
                     waist=waist, front=front, hem_front=hem_front, drape=drape, vent=vent, clear=clear)
    if tail and hem < 0.90:
        p.weights(M.w_hips(0.93, 0.70, 0.55))
        hang(p, tail, 0.90, 0.90 - hem, share=0.55)
        kit.cloth_prefixes.add(tail)
    opened = open > 0 or v > 0
    if detail is not False:
        style = _tailored(style, _top_tailoring(kit, hem, neck, ease, opened, g0 + 1e-4, detail))
        if folds:
            p, style = _with_folds(p, style, _top_folds(kit, hem, neck, ease, opened, g0 + 1e-4, style["dims"], folds))
    if bib:
        p.f = [f for f in p.f if min(abs(p.v[i][0]) for i in f) < bib and p.v[f[0]][1] < kit.body.centre_y(p.v[f[0]][2])]
    p = M.solidify(p, thick)
    kit.add(p, color, slot, cells=cells, **(style or {}))
    if open <= 0 and not bib:                                        # closed fronts hide the chest up to their neckline
        kit.skin["torso"] = max(kit.skin["torso"], (neck - v - 0.03) if v > 0 else neck - 0.012)
    if sleeves != "none":
        x1 = sleeve_to or {"long": S.WRIST_X - 0.012, "short": 0.300, "cap": 0.235, "elbow": 0.420}[sleeves]
        if detail is not False:
            sleeve_style = _tailored(sleeve_style, _sleeve_tailoring(kit, 0.090, x1, ease * 0.72,
                                                                    rolled=sleeves in ("elbow", "short")))
        for side in sleeve_sides:
            sl, st = _sleeve(kit, f"sleeve_{side}", side, 0.090, x1, ease * 0.72, cuff=cuff, puff=puff, bell=bell), sleeve_style
            if detail is not False and folds:
                sl, st = _with_folds(sl, st, _sleeve_folds(kit, 0.090, x1, ease * 0.72, st["dims"], folds))
            sl = M.solidify(sl, thick * 0.8)
            kit.add(sl, sleeve_color or color, slot, cells=(1, 2 if (cells[1] > 1 and x1 > 0.45) else 1), **(st or {}))
        kit.cover_arms(0.0, x1)
    else:
        kit.cover_arms(0.0, 0.155)


def skirt(kit, color, waist=1.035, length=0.36, flare=0.42, pleats=14, style=None, ease=0.008, slot="cloth",
          thick=0.004, layers=1, under=None):
    b = kit.body
    n = pleats * 4
    th = np.linspace(0.0, 2 * np.pi, n, endpoint=False)
    hem = waist - length
    for layer in range(layers):
        zs = np.linspace(waist + 0.012, hem + 0.035 * layer, 16)
        saw = np.abs(((th / (2 * np.pi) * pleats) % 1.0) - 0.5) * 2.0        # 0..1 triangle per pleat
        fold = np.where(((th / (2 * np.pi) * pleats) % 1.0) < 0.5, 1.0, 0.35)
        rings = []
        for z in zs:
            t = (waist - z) / length
            zb = max(z, 0.875)
            base = b.torso_ring(zb, ease + 0.004 * layer + 0.010 * M.smooth((waist - z) / 0.06), theta=th)
            k = 1.0 + flare * max(0.0, t) ** 0.85 * (1.0 + 0.10 * layer)
            amp = 0.13 * max(0.0, t) ** 1.1
            cen = np.array([0.0, b.centre_y(zb)])
            r = cen + (base[:, :2] - cen) * (k * (1.0 + amp * (saw * fold - 0.5)))[:, None]
            rings.append(np.column_stack([r, np.full(n, z)]))
        p = M.loft("skirt", None, np.array(rings), closed=True, vs=np.linspace(1.0, 0.0, len(zs)))
        p.weights(M.w_hips(0.95, 0.72, 0.55))
        hang(p, "skirt", waist - 0.07, length - 0.07)
        p = M.solidify(p, thick)
        st = _tailored(style, dict(dims=(_perim(rings[len(rings) // 2]), length), wrap=True,
                                   pleats=dict(n=pleats, depth=0.55), shade=dict(top=(0.03, 0.30), bottom=(0.07, 0.14)),
                                   seams=[("v", 1.0 - 0.030 / length, None, None)],
                                   stitch=[("v", 0.012 / length, None, None)]))
        kit.add(p, (under or color) if layer else color, slot, cells=(4, 2), **(st if not layer else {}))
    kit.cloth_prefixes.add("skirt")
    kit.cover_legs(hem + 0.06, 1.0)
    # shorts under the skirt so nothing is bare from below
    for side in ("l", "r"):
        s = _leg_shell(kit, "under", side, max(hem + 0.05, 0.74), 0.90, 0.003)
        kit.add(s, P.shade(color, v=0.74), "cloth", cells=(1, 1))
    hip = _torso_shell(kit, "under_hip", 0.80, 0.93, 0.002, n=28, cap0=True)
    kit.add(hip, P.shade(color, v=0.74), "cloth")


def pants(kit, color, waist=1.03, hem=0.10, ease=0.012, flare=0.0, cuff=0.0, style=None, slot="cloth",
          leg_style=None, taper=0.0, crease=True, detail=None, folds=1.0):
    """Trousers / shorts. taper: how much of the ease the legs lose from the knee down (0..1: straight ->
    slim); crease: pressed front crease; detail=False: no painted tailoring."""
    hip_ease = lambda z: ease * (0.6 + 0.4 * M.smooth((1.0 - z) / 0.1))
    hip = _torso_shell(kit, "pants_hip", 0.80, waist, hip_ease, n=36, cap0=True)
    hip.weights(M.w_hips(0.93, 0.80, 0.55))
    if detail is not False:
        style = _tailored(style, _hip_tailoring(kit, 0.80, waist, ease * 0.8))
        leg_style = _tailored(leg_style, _leg_tailoring(kit, hem, 0.885, ease, crease=crease))
    kit.add(hip, color, slot, cells=(2, 1), **(style or {}))
    for side in ("l", "r"):
        leg = _leg_shell(kit, f"pants_{side}", side, hem, 0.885, ease, flare=flare, cuff=cuff, taper=taper)
        st = leg_style
        if detail is not False and folds:
            leg, st = _with_folds(leg, st, _leg_folds(kit, hem, 0.885, ease, st["dims"], folds))
        leg = M.solidify(leg, 0.003) if hem > 0.12 else leg
        kit.add(leg, color, slot, cells=(1, 2), **(st or {}))
    kit.cover_legs(hem, 1.0)


def legwear(kit, color, top=0.60, style=None, ease=0.0018, bottom=S.ANKLE - 0.01):
    """Socks / stockings / thigh-highs up to `top`."""
    for side in ("l", "r"):
        leg = _leg_shell(kit, f"sock_{side}", side, bottom, top, ease, cuff=0.0)
        leg.outline *= 0.8
        H = top - bottom
        st = _tailored(style, dict(dims=(_perim(kit.body.leg_ring(0.5 * (top + bottom), ease)), H), wrap=True,
                                   shade=dict(bottom=(0.05, 0.12), under=[(1.0 - 0.012 / H, 0.012, 0.25)]),
                                   ribs=dict(n=22, v0=1.0 - 0.030 / H, depth=0.22),
                                   # knitted cloth stretched over the leg: a soft light down the shin
                                   gloss=[("u", 0.20, 0.070, 0.34), ("u", 0.90, 0.045, 0.18)], made=0.12))
        kit.add(leg, color, "cloth", cells=(1, 2), **st)
    kit.cover_legs(0.0, top)


def shoes(kit, color, kind="loafer", shaft=0.0, sole=(0.16, 0.14, 0.15), style=None, heel=0.0, cuff=0.0,
          toe=None):
    """Footwear. kind: loafer | sneaker | boot; shaft: top of the boot shaft (z)."""
    b = kit.body
    ys = np.array([0.046, 0.030, 0.000, -0.045, -0.095, -0.140, -0.168, -0.180])
    hw = np.array([0.022, 0.032, 0.036, 0.038, 0.041, 0.038, 0.028, 0.012])
    ht = np.array([0.070, 0.092, 0.100, 0.078, 0.052, 0.040, 0.032, 0.018])
    if kind == "sneaker":
        hw, ht = hw * 1.06, ht * 1.05
    base = 0.012 + heel
    for side, s in (("l", 1.0), ("r", -1.0)):
        rings = []
        for y, w, h in zip(ys, hw, ht):
            lift = heel * M.smooth((y + 0.06) / 0.09)
            rings.append(M.ring((s * S.HIP_X, y, base + lift * 0.0 + h * 0.5), (1, 0, 0), (0, 0, 1), w, h * 0.5,
                                14, power=2.7))
        up = M.loft(f"shoe_{side}", None, np.array(rings), closed=True, cap0=True, cap1=True)
        up.uv[:, 1] = np.clip((up.v[:, 2] - base) / 0.10, 0.0, 1.0)
        up.weights(M.w_leg(side, hip=False))
        kit.add(up, color, "cloth", **(style or {}))
        srings = [M.ring((s * S.HIP_X, y, z), (1, 0, 0), (0, 0, 1), w + 0.003, 0.004, 14, power=4.0)
                  for z in (0.004, base + 0.002) for y, w in zip(ys, hw)]
        srings = np.array(srings).reshape(2, len(ys), 14, 3)
        for layer in srings:
            so = M.loft(f"sole_{side}", None, layer, closed=True, cap0=True, cap1=True, outline=0.6)
            so.weights(M.w_leg(side, hip=False))
            kit.add(so, sole, "cloth")
        if heel > 0:
            hl = _box(f"heel_{side}", (s * S.HIP_X, 0.028, base * 0.5), (0.040, 0.036, base))
            hl.weights(M.w_leg(side, hip=False))
            kit.add(hl, sole, "cloth")
        if toe is not None:
            cap = M.loft(f"toe_{side}", None, np.array(rings[-4:]) + (0, -0.001, 0.001), closed=True, cap1=True,
                         outline=0.0)
            cap.v = (cap.v - (s * S.HIP_X, 0, base)) * (1.03, 1.0, 1.04) + (s * S.HIP_X, 0, base)
            cap.weights(M.w_leg(side, hip=False))
            kit.add(cap, toe, "cloth")
        if shaft > 0.11:
            sh = _leg_shell(kit, f"shaft_{side}", side, 0.075, shaft, 0.007, cuff=cuff)
            sh = M.solidify(sh, 0.004)
            kit.add(sh, color, "cloth", cells=(1, 2), **(style or {}))
    if shaft > 0.11:
        kit.cover_legs(0.0, shaft - 0.02)
    kit.cover_legs(0.0, S.ANKLE + 0.02)


def boots(kit, color, top=0.36, ease=0.009, cuff=None, trim=(0.90, 0.72, 0.30), straps=(0.17,), strap=None, buckle=None,
          flare=0.010, lace=True, peak=0.030, bottom=0.062):
    """Boot shafts from inside the shoe up to `top` (tucked-in trousers or stockings end inside them): leather folds
    at the ankle, a turned cuff that rises to a point at the front, buckled straps, a laced front.
    The foot itself is the wearer's shoe - give it the same colour (colors["shoes"])."""
    b = kit.body
    cuff = cuff if cuff is not None else P.shade(color, v=0.72)
    strap = strap if strap is not None else P.shade(color, v=0.60)
    buckle = buckle if buckle is not None else trim
    z0 = bottom
    H = top - z0
    for side, s in (("l", 1.0), ("r", -1.0)):
        fit = lambda z: ease + flare * M.smooth((z - top + 0.10) / 0.10) + 0.003 * M.smooth((z0 + 0.05 - z) / 0.05)
        sh = _leg_shell(kit, f"shaft_{side}", side, z0, top, fit)
        # the top edge: higher at the front (u 0.25)
        u, v = sh.uv[:, 0], sh.uv[:, 1]
        n = int(np.argmax(u >= 1.0 - 1e-9))                         # columns of the shell
        rise = peak * np.cos((u - 0.25) * 2 * np.pi) * M.smooth((v - 0.45) / 0.55)
        for i in np.nonzero(np.abs(rise) > 1e-4)[0]:              # (fitted to the leg at the height it ends up at)
            z = sh.v[i, 2] + rise[i]
            sh.v[i] = b.leg_ring(z, fit(min(z, top)), n=n, side=s)[int(round(u[i] * n)) % n]
        W = _perim(b.leg_ring(0.25, ease))
        f = F.Folds((W, H), wrap=True, seed=_seed(kit, "boot"), keep=0.02)
        f.rings(0.25, (z0 + 0.053) / H - z0 / H, span=0.62, n=3, gap=0.021, amp=0.0040, width=0.011, tilt=0.14)
        f.rings(0.75, (z0 + 0.063) / H - z0 / H, span=0.50, n=3, gap=0.022, amp=0.0040, width=0.011, tilt=0.14)
        band = 0.052 / H
        st = dict(dims=(W, H), wrap=True, top=[(0.006 / H, trim), (band, cuff), (0.005 / H, trim)],
                  hem=[(0.012 / H, cuff), (0.004 / H, trim)],
                  seams=[("u", 0.5, 0.0, 1.0 - band), ("u", 0.0, 0.0, 1.0 - band), ("u", 0.75, 0.0, 1.0)],
                  stitch=[("u", 0.02, 0.0, 1.0 - band), ("u", 0.48, 0.0, 1.0 - band)],
                  shade=dict(bottom=(0.05, 0.35), under=[(1.0 - band - 0.011 / H, 0.016, 0.45)]),
                  gloss=[("u", 0.13, 0.040, 0.60), ("u", 0.36, 0.018, 0.34), ("u", 0.90, 0.030, 0.34)])
        if lace:
            zs = np.arange(0.135, top - 0.085, 0.022)
            st["lines"] = [(0.215, (z - z0) / H, 0.285, (z + 0.013 - z0) / H) for z in zs] + \
                          [(0.285, (z - z0) / H, 0.215, (z + 0.013 - z0) / H) for z in zs]
            st["seams"] += [("u", 0.205, 0.10, 1.0 - band), ("u", 0.295, 0.10, 1.0 - band)]
        sh, st = _with_folds(sh, st, f)
        sh = M.solidify(sh, 0.004)
        kit.add(sh.weights(M.w_leg(side)), color, "cloth", cells=(2, 2), **st)
        for z in straps:
            w = 0.022
            bd = M.solidify(_leg_shell(kit, f"legstrap_{side}", side, z - w / 2, z + w / 2, lambda q: fit(q) + 0.006), 0.003)
            kit.add(bd.weights(M.w_leg(side)), strap, "cloth", dims=(W, w), wrap=True, hem=[(0.12, P.shade(strap, v=0.62))],
                    top=[(0.12, P.shade(strap, v=0.62))], gloss=[("v", 0.62, 0.16, 0.62)], made=0.28)
            ring = b.leg_ring(z, fit(z) + 0.009, n=24, side=s)
            c = ring[:, :2].mean(0)
            a = math.radians(38.0)
            want = np.array([s * math.cos(a), -math.sin(a)])
            q = ring[int(np.argmax((ring[:, :2] - c) @ want))]
            n = np.array([q[0] - c[0], q[1] - c[1], 0.0])
            _buckle(kit, q, n / np.linalg.norm(n), buckle, strap, size=(0.022, 0.026))
    kit.cover_legs(0.0, top - 0.02)


def collar(kit, color, kind="shirt", style=None, size=1.0, slot="cloth", z=1.398):
    """shirt: folded collar with points; stand: upright band; sailor: flap over the shoulders and back."""
    b = kit.body
    r0 = b.neck_r + 0.006
    if kind == "coat":
        # a coat collar: stands off the neck, open at the front, the leaf folded over onto the shoulders and
        # drawn out into two points beside the lapels
        g = math.radians(34)
        th = np.linspace(g, 2 * np.pi - g, 48)
        c, s = np.cos(th), np.sin(th)
        d = (np.minimum(th, 2 * np.pi - th) - g) / 0.50
        point = np.exp(-d ** 2)
        back = M.smooth((-c - 0.1) / 0.9)
        rows = []
        for dz, dr, k in ((-0.012, 0.030, 0.0), (0.012, 0.024, 0.0), (0.032, 0.024, 0.0), (0.043, 0.027, 0.0),
                          (0.046, 0.033, 0.05), (0.040, 0.042, 0.35), (0.022, 0.054, 0.75), (0.004, 0.066, 1.0)):
            rr = r0 + dr * (0.85 + 0.15 * size) + 0.012 * back + 0.020 * point * k
            zz = z + dz * size + 0.014 * back - (0.030 * point + 0.004) * k * size - 0.010 * point * (1 - k)
            rows.append(np.column_stack([s * rr * (1.0 + 0.06 * point * k), -c * rr * 1.04 + b.neck_c(z), zz]))
        p = M.solidify(M.loft("collar", None, np.array(rows), closed=False).weights(M.w_spine), 0.004)
        kit.add(p, color, slot, cells=(2, 1), **(style or dict(dims=(0.5, 0.10))))
    elif kind in ("shirt", "stand"):
        g = math.radians(16) if kind == "shirt" else 0.0
        th = np.linspace(g, 2 * np.pi - g, 38) if kind == "shirt" else np.linspace(0.0, 2 * np.pi, 40, endpoint=False)
        c, s = np.cos(th), np.sin(th)
        rows = []
        if kind == "shirt":
            # a folded collar: the stand rises round the neck, the leaf turns over and lies on the shoulders,
            # running out into two points over the chest
            d = (np.minimum(th, 2 * np.pi - th) - g) / 0.42
            point = np.exp(-d ** 2)
            back = M.smooth((-c - 0.2) / 0.8)
            for dz, dr, k in ((0.000, 0.000, 0.0), (0.030, 0.002, 0.0), (0.035, 0.009, 0.0), (0.024, 0.021, 0.45),
                              (0.008, 0.034 * size, 1.0)):
                rr = r0 + dr * (1.0 + 0.30 * point * k)
                zz = z + dz - (0.034 * size * point + 0.006 * back) * k
                y = -c * rr * 1.08 + b.neck_c(z + dz) - 0.010 * point * k
                rows.append(np.column_stack([s * rr * (1.0 + 0.10 * point * k), y, zz]))
        else:
            # the foot runs out under the garment's neckline: skin showed in the corner over the shoulder
            for zf, ez, up in ((1.372, 0.008, -0.026), (1.388, 0.014, -0.014)):
                foot = b.torso_ring(zf, ez, theta=th)
                rows.append(np.column_stack([foot[:, :2], np.full(len(th), z + up)]))
            for dz, dr in ((-0.006, 0.012), (0.004, 0.006), (0.020 * size, 0.004), (0.036 * size, 0.007), (0.039 * size, 0.006)):
                rr = r0 + dr
                y = -c * rr * 1.08 + b.neck_c(z + dz)
                rows.append(np.column_stack([s * rr, y, np.full(len(th), z + dz)]))
        p = M.loft("collar", None, np.array(rows), closed=kind == "stand",
                   vs=np.array([0.0, 0.02, 0.05, 0.25, 0.60, 0.94, 1.0]) if kind == "stand" else None)
        p = M.solidify(p.weights(M.w_spine), 0.003)
        if kind == "stand":
            style = _tailored(style, dict(dims=(0.36, 0.05), wrap=True, seams=[("v", 0.30, None, None), ("u", 0.0, 0.0, 1.0)], stitch=[("v", 0.90, None, None)],
                                          shade=dict(bottom=(0.016, 0.45))))
        kit.add(p, color, slot, cells=(2, 1) if kind == "stand" else (1, 1), **(style or {}))
    else:
        g = math.radians(7)
        th = np.linspace(g, 2 * np.pi - g, 48)
        c = np.cos(th)
        front = M.smooth((c - 0.25) / 0.75)                  # 1 at the chest centre
        backw = M.smooth((-c - 0.35) / 0.5)                  # 1 across the back
        drop = 0.022 + 0.115 * size * front ** 1.5 + 0.095 * size * backw
        rows = []
        ks = np.linspace(0.0, 1.0, 7)
        for k in ks:
            zz = 1.408 - drop * k
            # the flap narrows towards the V point at the front: along the body, not through it
            turn = np.where(th > np.pi, th - 2 * np.pi, th) * (1.0 - 0.55 * front * k)
            pts = np.array([b.torso_ring(float(zq), 0.019 + 0.003 * k, theta=np.array([tq]))[0]
                            for zq, tq in zip(np.minimum(zz, 1.405), turn)])
            pts[:, 2] = zz
            rows.append(pts)
        p = M.loft("sailor", None, np.array(rows), closed=False, vs=np.linspace(1.0, 0.0, len(ks)))
        p = M.solidify(p.weights(M.w_torso), 0.003)
        kit.add(p, color, slot, cells=(2, 1), **(style or {}))


def _front_gap(open, v, neck=1.392):
    """The front opening's half angle by height, as top() cuts it."""
    return lambda z: math.radians(open) + (0.42 * float(M.smooth((z - (neck - v)) / max(v, 1e-3))) if v > 0 else 0.0)


def wing_collar(kit, color, inner=None, trim=None, height=0.052, flare=0.034, open=30.0, tip=0.026, slot="cloth", z=1.392):
    """The academy's collar: a stiff stand that leaves the neck, opens at the front and runs up into two points turned
    outwards. inner: colour of its lining; trim: the piping along the edge."""
    b = kit.body
    g = math.radians(open)
    th = np.linspace(g, 2 * np.pi - g, 56)
    c, s = np.cos(th), np.sin(th)
    d = np.minimum(th, 2 * np.pi - th) - g                       # rad from the front edge
    point = np.exp(-(d / 0.30) ** 2)
    r0 = b.neck_r + 0.012
    rows = []
    for zf, ez, up in ((1.372, 0.010, -0.024), (1.388, 0.016, -0.010)):       # the foot, under the garment's neckline
        foot = b.torso_ring(zf, ez, theta=th)
        rows.append(np.column_stack([foot[:, :2], np.full(len(th), z + up)]))
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        h = height * (0.92 + 0.10 * M.smooth((-c) / 0.8)) + tip * point
        rr = r0 + 0.010 + (flare * (0.55 + 0.45 * M.smooth((c + 0.2) / 0.9)) + 0.022 * point) * t ** 1.35
        rows.append(np.column_stack([s * rr * (1.0 + 0.10 * point * t), -c * rr * 1.06 + b.neck_c(z) + 0.004, z - 0.002 + h * t]))
    grid = np.array(rows)
    p = M.solidify(M.loft("collar", None, grid, closed=False).weights(M.w_spine), 0.0045)
    st = dict(dims=(0.46, 0.09), shade=dict(bottom=(0.016, 0.35)))
    if trim is not None:
        st.update(top=[(0.12, trim)], edge=[(0.022, trim)])
    kit.add(p, color, slot, cells=(2, 1), **st)
    if inner is not None:
        # the lining: the same leaf a little further in, facing the neck
        n = grid[2:].copy()
        cen = np.array([0.0, b.neck_c(z) + 0.004])
        q = n[..., :2] - cen
        n[..., :2] = cen + q * (1.0 - 0.0052 / np.maximum(np.linalg.norm(q, axis=-1), 1e-6))[..., None]
        n[-1, :, 2] -= 0.003
        lin = M.loft("collar_lining", None, n[:, ::-1], closed=False, outline=0.0).weights(M.w_spine)
        kit.add(lin, inner, "cloth", cells=(1, 1), made=0.25, dims=(0.46, 0.06), shade=dict(bottom=(0.030, 0.6)))


def panels(kit, color, trim=None, open=0.0, v=0.10, bottom=1.205, width=0.058, cut=1.262, stud=None, ring=(0.90, 0.72, 0.30), ease=0.030, slot="cloth",
           stud_z=1.345):
    """The stiff plates down both sides of the academy jacket's opening: broad on the collar bones, cut to a point over
    the breastbone, a stud on each. open / v: as the jacket's own top()."""
    b = kit.body
    gap = _front_gap(open, v)
    zs = np.linspace(1.386, bottom, 22)
    us = np.linspace(0.0, 1.0, 9)
    for sd, sg in (("l", 1.0), ("r", -1.0)):
        rows = []
        for z in zs:
            w = width * (1.0 + 0.22 * M.smooth((z - 1.31) / 0.06)) * (1.0 if z > cut else max(0.0, (z - bottom) / (cut - bottom)))
            r = float(np.hypot(*(b.torso_ring(z, ease, theta=np.array([gap(z)]))[0, :2] - (0.0, b.centre_y(z)))))
            th = gap(z) + 0.004 / r + us * (w + 0.0015) / r
            row = b.torso_ring(z, ease, theta=sg * th)
            row[:, 2] = z
            rows.append(row)
        P0 = np.array(rows)
        # seated on the jacket as one stiff plate: how far it has to stand off is evened out over the whole of it
        from scipy import ndimage
        off = np.linalg.norm(_over_layers(kit, P0.reshape(-1, 3), 0.0035).reshape(P0.shape) - P0, axis=-1)
        off = ndimage.gaussian_filter(ndimage.maximum_filter(off, (7, 5), mode="nearest"), (2.5, 2.0), mode="nearest")
        for i, z in enumerate(zs):
            q = P0[i, :, :2] - (0.0, b.centre_y(z))
            P0[i, :, :2] += q / np.linalg.norm(q, axis=1, keepdims=True) * off[i][:, None]
        k = int(np.argmin(np.abs(zs - cut)))                     # straight edges above and below the corner
        for part in (slice(0, k + 1), slice(k, None)):
            P0[part, :, :2] = 0.25 * P0[part, :, :2] + 0.75 * ndimage.gaussian_filter1d(P0[part, :, :2], 3.0, axis=0, mode="nearest")
        if sg < 0:
            P0 = P0[:, ::-1]
        p = M.loft(f"panel_{'left' if sg > 0 else 'right'}", None, P0, closed=False, vs=np.linspace(1.0, 0.0, len(zs)))
        p = M.solidify(p.weights(M.w_torso), 0.005)
        st = dict(dims=(width, 1.386 - bottom), gradient=(P.shade(color, v=0.80, s=1.05), 0.10, 0.75), gloss=[("u", 0.36, 0.11, 0.30)], made=0.25,
                  stitch=[("u", 0.16, 0.0, 1.0), ("u", 0.84, 0.0, 1.0)])
        if trim is not None:
            st["edge"] = [(0.10, trim)]
        kit.add(p, color, slot, cells=(1, 2), **st)
        if stud is not None:
            i = int(np.argmin(np.abs(zs - stud_z)))
            mid = P0[i, 4]
            du, dv = P0[i, 5] - P0[i, 3], P0[i - 1, 4] - P0[i + 1, 4]
            du, dv = du / np.linalg.norm(du), dv / np.linalg.norm(dv)
            n = np.cross(du, dv)
            n *= np.sign(n[1]) * -1.0 / np.linalg.norm(n)
            for col, k0, k1, r in ((ring, 0.003, 0.008, 0.0135), (stud, 0.007, 0.012, 0.0090)):
                rg = [M.ring(mid + n * d, du, np.cross(n, du), r * q, r * q, 16) for d, q in ((k0, 1.0), (0.6 * k0 + 0.4 * k1, 1.0), (k1, 0.72))]
                kit.add(M.loft("button", None, np.array(rg), closed=True, cap1=True, outline=0.5).weights(M.w_torso), col, "cloth", finish="metal")


def cuffs(kit, color, trim=None, x0=0.565, x1=0.655, ease=0.020, flare=0.012, stud=None, slot="cloth", sides=("l", "r")):
    """Broad turned-back cuffs, wider towards the elbow."""
    for sd in sides:
        p = _sleeve(kit, f"sleeve_{sd}", sd, x0, x1, lambda x: ease + flare * (x1 - x) / (x1 - x0), n=20)
        p = M.solidify(p, 0.005)
        st = dict(dims=(0.26, x1 - x0), wrap=True, seams=[("u", 0.75, 0.0, 1.0)])
        if trim is not None:
            st.update(hem=[(0.14, trim)], top=[(0.14, trim)])
        kit.add(p, color, slot, cells=(1, 1), **st)


def bow(kit, color, z=1.335, size=1.0, tails=0.06, y=None, x=0.0, bone=None, style=None, knot=None):
    """Ribbon bow (chest by default; give `bone` + position for hair bows)."""
    b = kit.body
    if y is None:
        y = b.front_y(z) - (0.036 if any(p.name == "sailor" for p in kit.parts) else 0.022)      # on top of the flaps
    c = np.array([x, y, z])
    parts = []
    for sx in (1.0, -1.0):
        t = np.linspace(0.0, 1.0, 9)
        path = c + np.column_stack([sx * 0.056 * size * t, 0.004 * np.sin(t * np.pi), 0.016 * size * t ** 1.3])
        r = 0.019 * size * np.sin(np.clip(t * 0.92 + 0.10, 0, 1) * np.pi * 0.62) ** 0.8 + 0.003
        parts.append(M.tube("bow", None, path, r, n=10, up=(0, 1, 0), flat=0.24, power=2.6))
        if tails:
            tp = c + np.column_stack([sx * (0.008 + 0.026 * t ** 1.2), -0.004 * t, -tails * t])
            parts.append(M.tube("bowtail", None, tp, 0.010 * size * (0.75 + 0.55 * t), n=8, up=(0, 1, 0), flat=0.20,
                                power=3.0))
    parts.append(_box("knot", c, (0.018 * size, 0.014, 0.020 * size)))
    for i, p in enumerate(parts):
        p.rigid(bone) if bone else p.weights(M.w_spine)
        kit.add(p, (knot or color) if i == len(parts) - 1 else color, "cloth", **(style or {}))


def tie(kit, color, z=1.375, length=0.20, style=None):
    b = kit.body
    t = np.linspace(0.0, 1.0, 9)
    zz = z - length * t
    y = np.array([b.front_y(q) for q in zz]) - 0.020
    w = 0.014 + 0.016 * np.sin(np.clip(t * 1.15, 0, 1) * np.pi * 0.5) - 0.020 * M.smooth((t - 0.86) / 0.14)
    p = M.tube("tie", None, np.column_stack([np.zeros(9), y, zz]), w, n=8, up=(0, 1, 0), flat=0.22)
    kit.add(p.weights(M.w_spine), color, "cloth", **(style or {}))
    kit.add(_box("tieknot", (0, y[0] + 0.002, z + 0.004), (0.026, 0.014, 0.024)).weights(M.w_spine), color, "cloth")


def _pouch_style(col):
    """Leather box: a darker flap with a stitched edge, sheen on the lid and body, worn corners."""
    return dict(dims=(0.20, 0.10), wrap=True, top=[(0.40, P.shade(col, v=0.80))], hem=[(0.10, P.shade(col, v=0.62))],
                seams=[("v", 0.60, None, None)], stitch=[("v", 0.65, None, None), ("v", 0.14, None, None)],
                shade=dict(under=[(0.60, 0.014, 0.5)]), gloss=[("v", 0.80, 0.07, 0.42), ("v", 0.40, 0.06, 0.30)])


def belt(kit, color, z=1.02, width=0.026, buckle=(0.86, 0.70, 0.30), pouch=None, ease=0.016, tilt=0.0, over=False):
    """Belt with a buckle; pouch: colour of a deck box worn on the left hip; over: worn over a coat, lying on its cloth."""
    b = kit.body
    th = np.linspace(0.0, 2 * np.pi, 40, endpoint=False)
    rings, out_x, out_y = [], 0.0, 0.0
    for dz in (-width / 2, width / 2):
        r = b.torso_ring(z + dz, ease, theta=th)
        r[:, 2] += tilt * np.sin(th) * 0.5
        rings.append(r)
    if over:
        mid = 0.5 * (rings[0] + rings[1])
        lie = _over_layers(kit, mid, 0.004)
        q = mid[:, :2] - (0.0, b.centre_y(z))
        r0 = np.linalg.norm(q, axis=1)
        r1 = np.linalg.norm(lie[:, :2] - (0.0, b.centre_y(z)), axis=1)
        for _ in range(4):                                      # taut: it spans the hollows of the cloth
            r1 = np.maximum(r1, (np.roll(r1, 1) + np.roll(r1, -1)) * 0.5)
        for r in rings:
            r[:, :2] += q / r0[:, None] * (r1 - r0)[:, None]
        out_x, out_y = float((r1 - r0)[len(th) // 4]), float((r1 - r0)[0])
    p = M.solidify(M.loft("belt", None, np.array(rings), closed=True), 0.004)
    kit.add(p.weights(M.w_spine), color, "cloth", dims=(0.8, width), edge=[], gloss=[("v", 0.62, 0.16, 0.62)], made=0.28,
            hem=[(0.12, P.shade(color, v=0.62))], top=[(0.12, P.shade(color, v=0.62))],
            stitch=[("v", 0.20, None, None), ("v", 0.80, None, None)], wrap=True)
    fy = b.front_y(z) - ease - out_y
    bk = _box("buckle", (0, fy - 0.004, z), (0.036, 0.010, width * 1.30))
    kit.add(bk.weights(M.w_spine), buckle, "cloth", finish="metal")
    # a frame buckle: the belt shows through its window, a prong across it
    kit.add(_box("buckle", (0, fy - 0.0075, z), (0.024, 0.006, width * 0.78)).weights(M.w_spine), color, "cloth", finish="leather")
    kit.add(_box("buckle", (0.002, fy - 0.0095, z), (0.020, 0.004, width * 0.20)).weights(M.w_spine), buckle, "cloth", finish="metal")
    if pouch is not None:
        a = b.side_x(z - 0.04) + out_x
        cy = b.centre_y(z - 0.04)
        bx = _box("deckbox", (a + ease + 0.016, cy - 0.012, z - 0.045), (0.030, 0.062, 0.080))
        kit.add(bx.weights(M.w_spine), pouch, "cloth", **_pouch_style(pouch))
        clasp = _box("clasp", (a + ease + 0.033, cy - 0.012, z - 0.030), (0.006, 0.016, 0.016))
        kit.add(clasp.weights(M.w_spine), buckle, "cloth", finish="metal")


def band(kit, color, side="l", x=0.27, width=0.035, ease=0.012, style=None):
    """Arm band / bracelet / cuff."""
    for sd in (("l", "r") if side == "both" else (side,)):
        p = M.solidify(_sleeve(kit, f"band_{sd}", sd, x - width / 2, x + width / 2, ease), 0.003)
        kit.add(p, color, "cloth", **(style or {}))


def gloves(kit, color, cuff=0.60, style=None, fingerless=False):
    b = kit.body
    for side in ("l", "r"):
        if not fingerless:
            h = b.hand(None, side, scale=(0.88 if b.female else 1.0) * 1.06)
            h.uv[:] = 0.5
            kit.add(h, color, "cloth")
        p = M.solidify(_sleeve(kit, f"glove_{side}", side, cuff, S.WRIST_X + (0.045 if fingerless else 0.004), 0.006,
                               cuff=0.0), 0.003)
        kit.add(p, color, "cloth", **(style or {}))
    kit.cover_arms(cuff, S.WRIST_X + 0.1)
    kit.skin["hands"] = fingerless


def cape(kit, color, length=0.55, spread=110.0, style=None, top=1.385, flare=0.10, lining=None):
    """Cape hanging down the back from the shoulders."""
    b = kit.body
    a0 = math.radians(180.0 - spread)
    th = np.linspace(a0, 2 * np.pi - a0, 26)
    rows = []
    zs = np.linspace(top, top - length, 12)
    for z in zs:
        t = (top - z) / length
        ring_ = b.torso_ring(np.clip(z, 0.86, 1.375), 0.026 + flare * t ** 1.3, theta=th)
        ring_[:, :2] *= 1.0 + 0.03 * np.sin(th * 9.0)[:, None] * t
        ring_[:, 2] = z
        rows.append(ring_)
    p = M.loft("cape", None, np.array(rows), closed=False, vs=np.linspace(1.0, 0.0, len(zs)))
    p.weights(M.w_torso)
    hang(p, "coattail", top - 0.16, length - 0.16, share=0.85)
    kit.cloth_prefixes.add("coattail")
    kit.add(M.solidify(p, 0.004), color, "cloth", cells=(2, 2), **(style or {}))
    clasp = _box("capeclasp", (0, b.front_y(1.36) - 0.02, 1.365), (0.03, 0.012, 0.02))
    kit.add(clasp.weights(M.w_spine), (lining or (0.86, 0.70, 0.30)), "cloth")


def scarf(kit, color, style=None, tail=0.22):
    b = kit.body
    th = np.linspace(0.0, 2 * np.pi, 22)
    nc = b.neck_c(1.404)
    path = np.column_stack([np.sin(th) * (b.neck_r + 0.020), -np.cos(th) * (b.neck_r + 0.024) + nc,
                            1.420 + 0.006 * np.cos(th)])
    p = M.tube("scarf", None, path, 0.022, n=10, flat=0.85, cap0=False, cap1=False)
    kit.add(p.weights(M.w_spine), color, "cloth", **(style or {}))
    t = np.linspace(0.0, 1.0, 8)
    tp = np.column_stack([0.030 + 0.02 * t, nc - 0.002 - b.neck_r - 0.045 - 0.03 * np.sin(t * 2.0), 1.415 - tail * t])
    tl = M.tube("scarftail", None, tp, 0.024 + 0.006 * t, n=8, up=(0, 1, 0), flat=0.25)
    kit.add(tl.weights(M.w_spine), color, "cloth", **(style or {}))
    kit.skin["torso"] = max(kit.skin["torso"], 1.39)


def _on_front(kit, P, gap=0.0016, reach=0.011):
    """Chest points (K, 3) seated `gap` in front of whatever is worn there, in one plane so that a badge stays
    flat; where nothing is worn they stay as they are."""
    parts = [p.v for p in kit.parts if len(p.v) >= 60 and not p.name.startswith(("collar", "sailor", "strap"))
             or p.name == "emblem"]
    if not parts:
        return P
    V = np.concatenate(parts)
    V = V[V[:, 1] < kit.body.centre_y(float(np.clip(P[:, 2].mean(), 0.8, 1.40)))]
    y = np.full(len(P), np.nan)
    for i, q in enumerate(P):
        near = np.hypot(V[:, 0] - q[0], V[:, 2] - q[2]) < reach
        if near.any():
            y[i] = V[near, 1].min()
    ok = np.isfinite(y)
    out = P.copy()
    if ok.sum() == 1 and len(P) == 1:
        out[0, 1] = y[0] - gap
    elif ok.sum() >= 3:
        A = np.column_stack([P[:, 0], P[:, 2], np.ones(len(P))])
        k = np.linalg.lstsq(A[ok], y[ok], rcond=None)[0]
        plane = A @ k
        out[:, 1] = plane - gap - max(0.0, float((plane[ok] - y[ok]).max()))
    return out


def emblem(kit, color, z=1.27, x=0.062, size=0.016, kind="star", lift=0.024):
    """Small badge on the chest (original geometric marks: star | diamond | disc)."""
    b = kit.body
    n = {"star": 10, "diamond": 4, "disc": 16}[kind]
    a = np.linspace(0, 2 * np.pi, n, endpoint=False) + (math.pi / 2)
    r = np.where(np.arange(n) % 2 == 0, 1.0, 0.45) * size if kind == "star" else np.full(n, size)
    ring0 = []
    for ai, ri in zip(a, r):
        px, pz = x + math.cos(ai) * ri, z + math.sin(ai) * ri
        ring0.append((px, b.front_y(pz, px) - lift, pz))
    ring0 = _on_front(kit, np.array(ring0))
    p = M.loft("emblem", None, np.array([ring0, ring0 + (0, -0.003, 0)]), closed=True, cap1=True, outline=0.6)
    kit.add(p.weights(M.w_torso), color, "cloth", finish="metal")


def buttons(kit, color, z0=1.08, z1=1.30, n=3, x=0.022, r=0.008, double=False):
    b = kit.body
    for z in np.linspace(z0, z1, n):
        for sx in ((1.0, -1.0) if double else (1.0,)):
            c = _on_front(kit, np.array([[sx * x, b.front_y(z) - 0.017, z]]), 0.0012)[0]
            rings = [M.ring(c + (0, -d, 0), (1, 0, 0), (0, 0, 1), r * k, r * k, 10) for d, k in ((0, 1.0), (0.004, 0.8))]
            p = M.loft("button", None, np.array(rings), closed=True, cap1=True, outline=0.5)
            kit.add(p.weights(M.w_spine), color, "cloth", finish="metal")


def hairband(kit, color, head, width=0.012, at=0.20, style=None):
    """Band over the top of the head from ear to ear."""
    th = np.linspace(np.radians(-96), np.radians(96), 22)
    rows = []
    for ds in (-width, width):
        s = at + ds * 2.2 + 0.30 * np.abs(np.sin(th)) ** 2.2
        rows.append(head.scalp(th, s, 0.041)[0])
    p = M.solidify(M.loft("hairband", None, np.array(rows), closed=False), 0.004)
    kit.add(p.rigid("head"), color, "cloth", **(style or {}))


def glasses(kit, color, head, round_=0.9, lens=None):
    e = head.eye
    rw, rh = e["hw"] * 1.22, e["h"] * 0.60 * (0.8 + 0.4 * round_)
    for sx in (1.0, -1.0):
        a = np.linspace(0, 2 * np.pi, 20, endpoint=False)
        pw = 2.0 + (1.0 - round_) * 3.0
        x = sx * e["cx"] + np.sign(np.cos(a)) * np.abs(np.cos(a)) ** (2 / pw) * rw
        z = e["cz"] + 0.001 + np.sign(np.sin(a)) * np.abs(np.sin(a)) ** (2 / pw) * rh
        path = head.project(x, z, 0.012)
        path = np.concatenate([path, path[:1]])
        p = M.tube("rim", None, path, 0.0011, n=6, cap0=False, cap1=False, outline=0.0)
        kit.add(p.rigid("head"), color, "cloth")
        ear = head.project(np.array([sx * (e["cx"] + rw)]), np.array([e["cz"] + 0.003]), 0.012)[0]
        arm_ = np.array([ear, ear + (sx * 0.012, 0.085, 0.004)])
        kit.add(M.tube("temple", None, arm_, 0.0010, n=5, outline=0.0).rigid("head"), color, "cloth")
    br = head.project(np.array([-0.012, 0.0, 0.012]), np.full(3, e["cz"] + 0.004), 0.013)
    kit.add(M.tube("bridge", None, br, 0.0010, n=5, outline=0.0).rigid("head"), color, "cloth")


def _strap_part(name, P, N, width, thick):
    """Flat strap along points P (K, 3) lying on a surface with outward normals N: a thin box section."""
    tan = np.gradient(P, axis=0)
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
    side = np.cross(N, tan)
    side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-12)
    h = width / 2
    rings = np.stack([P + side * h + N * thick, P - side * h + N * thick, P - side * h, P + side * h], axis=1)
    return M.loft(name, None, rings, closed=True, cap0=True, cap1=True, outline=0.7)


def _buckle(kit, at, normal, color, strap_color, size=(0.030, 0.026), name="buckle"):
    """Frame buckle lying on a strap: plate, window showing the strap, prong."""
    n = np.asarray(normal, np.float64)
    rot = math.atan2(-n[0], n[1])
    w, h = size
    for off, (sx, sy, sz), col in ((0.004, (w, 0.008, h), color), (0.0075, (w * 0.66, 0.005, h * 0.6), strap_color),
                                   (0.0095, (w * 0.10, 0.004, h * 0.62), color)):
        kit.add(_box(name, np.asarray(at) + n * off, (sx, sy, sz), rot_z=rot).weights(M.w_spine), col, "cloth",
                finish="metal" if col is color else "leather")


def _on_torso(b, path, ease):
    """Points (K, 3) and outward normals of a [(z, azimuth deg)] path on the torso surface."""
    path = np.asarray(path, np.float64)
    seg = np.linspace(0.0, 1.0, len(path))
    t = np.linspace(0.0, 1.0, max(24, 12 * len(path)))
    zs = np.interp(t, seg, path[:, 0])
    th = np.radians(np.interp(t, seg, path[:, 1]))
    Q = np.array([b.torso_ring(min(z, 1.405), ease, theta=[a])[0] for z, a in zip(zs, th)])
    Q[:, 2] = zs
    cy = np.array([b.centre_y(min(z, 1.405)) for z in zs])
    N = np.stack([Q[:, 0], Q[:, 1] - cy, np.zeros(len(Q))], axis=1)
    N[:, 2] = np.clip(zs - 1.36, 0.0, None) * 6.0              # near the shoulder line the strap faces up
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
    return Q, N


def strap(kit, color, path, width=0.024, ease=0.012, thick=0.0035, buckles=(), buckle=(0.80, 0.82, 0.86),
          pouch=None, style=None, name="strap", over=None, rise=0.040):
    """Strap lying on the torso along `path` [(z, azimuth deg)] (0 = front centre, + = the character's left;
    straps over the shoulder start at z ~1.425); buckles: fractions along it; pouch: (fraction, colour) of a
    small pouch hanging from it; over: the back half's path (from the shoulder down) - the strap then runs
    over the shoulder, `rise` metres above the shoulder line, as one piece."""
    b = kit.body
    Q, N = _on_torso(b, path, ease)
    if over is not None:
        Qb, Nb = _on_torso(b, over, ease)
        nf = len(Q)
        front_i = lambda f: nf - 1 - int(round(f * (nf - 1)))      # index along the front half, after reversing
        p0, p2 = Q[0], Qb[0]
        p1 = 0.5 * (p0 + p2) + np.array([0.0, 0.0, rise])
        s = np.linspace(0.0, 1.0, 12)[1:-1, None]
        bridge = (1 - s) ** 2 * p0 + 2 * (1 - s) * s * p1 + s ** 2 * p2
        up = np.array([0.0, 0.0, 1.0])
        nb = np.array([_n / np.linalg.norm(_n) for _n in (up * 0.8 + (1 - s) * N[0] * 0.4 + s * Nb[0] * 0.4)])
        Q = np.concatenate([Q[::-1], bridge, Qb])
        N = np.concatenate([N[::-1], nb, Nb])
        tot = len(Q) - 1
        buckles = [front_i(f) / tot for f in buckles]
        if pouch is not None:
            pouch = (front_i(pouch[0]) / tot, pouch[1])
    Q = _over_layers(kit, Q, 0.005)                               # it lies on the coat, wherever the coat drapes
    if over is not None:
        Q[nf - 1: nf + 11] = _over_shoulder(kit, Q[nf - 1: nf + 11], 0.004)
        # stiff leather: the run over the shoulder is one even curve, and the band faces away from it
        from scipy import ndimage
        up = np.exp(-(np.maximum(1.33 - Q[:, 2], 0.0) / 0.03) ** 2)[:, None]
        sm = ndimage.gaussian_filter1d(Q, 2.6, axis=0, mode="nearest")
        lift = np.maximum(Q[:, 2:] - sm[:, 2:], 0.0) * up
        Q = Q * (1.0 - up) + sm * up
        Q[:, 2:] += ndimage.gaussian_filter1d(ndimage.maximum_filter1d(lift, 5, axis=0), 2.0, axis=0)
        N = ndimage.gaussian_filter1d(N, 3.0, axis=0, mode="nearest")
        T = np.gradient(Q, axis=0)
        T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9)
        N = N - T * (N * T).sum(1, keepdims=True)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
    st = dict(edge=[(0.10, P.shade(color, v=0.70))], stitch=[("u", 0.22, 0.0, 1.0), ("u", 0.78, 0.0, 1.0)],
              gloss=[("u", 0.125, 0.035, 0.40)], made=0.28)
    st.update(style or {})
    kit.add(_strap_part(name, Q, N, width, thick).weights(M.w_spine), color, "cloth", **st)
    for f in buckles:
        i = int(round(f * (len(Q) - 1)))
        _buckle(kit, Q[i] + N[i] * thick, N[i], buckle, color)
    if pouch is not None:
        f, col = pouch
        i = int(round(f * (len(Q) - 1)))
        c = Q[i] + N[i] * (thick + 0.016) + np.array([0.0, 0.0, -0.035])
        rot = math.atan2(-N[i][0], N[i][1])
        kit.add(_box("deckbox", c, (0.058, 0.026, 0.072), rot_z=rot).weights(M.w_spine), col, "cloth",
                **_pouch_style(col))
        _buckle(kit, c + N[i] * 0.013 + np.array([0.0, 0.0, 0.014]), N[i], buckle, col, size=(0.014, 0.016),
                name="clasp")


def tails(kit, color, at=((62.0, 0.30),), z=0.975, width=0.026, tip=(0.80, 0.82, 0.86), prefix="coattail", drop=0.38, thick=0.0035):
    """Loose strap ends hanging from the belt over the coat, each with a pointed metal end. at: [(azimuth deg, length)]."""
    b = kit.body
    for a, ln in at:
        n = 22
        zs = np.linspace(z, z - ln, n)
        th = np.radians(a)
        P = np.array([b.torso_ring(max(q, 0.875), 0.034, theta=[th])[0] for q in zs])
        P[:, 2] = zs
        P = _over_layers(kit, P, 0.006)
        cy = b.centre_y(0.90)
        r = np.maximum.accumulate(np.hypot(P[:, 0], P[:, 1] - cy))            # it hangs: never back in under the coat
        d = np.array([math.sin(th), -math.cos(th)])
        P[:, 0], P[:, 1] = d[0] * r, cy + d[1] * r
        N = np.tile([d[0], d[1], 0.0], (n, 1))
        w = M.w_hips(0.93, 0.70, 0.55)

        def done(p, *args, **kw):
            p.weights(w)
            hang(p, prefix, 0.90, drop, share=0.55)
            kit.add(p, *args, **kw)
        k = n - 5
        done(_strap_part("strap_tail", P[:k + 1], N[:k + 1], width, thick), color, "cloth", edge=[(0.10, _dim(color))],
             stitch=[("u", 0.22, 0.0, 1.0), ("u", 0.78, 0.0, 1.0)], gloss=[("u", 0.125, 0.035, 0.40)], made=0.28)
        # the metal end: a plate that comes to a point
        s = np.array([1.0, 0.0, 0.0]) * -N[0][1] + np.array([0.0, 1.0, 0.0]) * N[0][0]
        rows = []
        for i, f in zip(range(k - 1, n), (1.20, 1.25, 1.25, 1.22, 0.75, 0.04)):
            h = 0.5 * width * f
            rows.append([P[i] + s * h + N[i] * 0.0045, P[i] + N[i] * 0.0085, P[i] - s * h + N[i] * 0.0045, P[i] - s * h - N[i] * 0.001, P[i] + s * h - N[i] * 0.001])
        done(M.loft("clasp_tail", None, np.array(rows), closed=True, cap0=True, cap1=True, outline=0.6), tip, "cloth", finish="metal")


def _dim(color):
    """The worn edge of a strap (tails() keeps `P` for its points)."""
    return P.shade(color, v=0.70)


def legstrap(kit, color, side="r", z=0.72, width=0.026, ease=0.006, buckle=(0.80, 0.82, 0.86), pouch=None,
             pouch_at=0.0, buckle_at=35.5):
    """Strap round the thigh with a buckle on the outer front; pouch: colour of a slim pouch on the outside.
    pouch_at / buckle_at: degrees round the thigh from its outer side towards the front (negative: towards
    the back - a pouch at about -40 sits behind the hanging hand instead of under it)."""
    b = kit.body
    s = 1.0 if side == "l" else -1.0
    p = M.solidify(_leg_shell(kit, f"legstrap_{side}", side, z - width / 2, z + width / 2, ease), 0.003)
    kit.add(p, color, "cloth", dims=(0.5, width), wrap=True, hem=[(0.12, P.shade(color, v=0.62))], top=[(0.12, P.shade(color, v=0.62))],
            stitch=[("v", 0.20, None, None), ("v", 0.80, None, None)], gloss=[("v", 0.62, 0.16, 0.62)], made=0.28)
    ring = b.leg_ring(z, ease + 0.003, n=24, side=s)
    cx = float(ring[:, 0].mean())
    cyy = float(ring[:, 1].mean())
    for ang, what in ((buckle_at, "buckle"), (pouch_at, "pouch")):
        # the ring point in that direction from the thigh's axis (outer side = +x on the left leg, -x on the right)
        a = math.radians(ang)
        want = np.array([s * math.cos(a), -math.sin(a)])
        q = ring[int(np.argmax((ring[:, :2] - (cx, cyy)) @ want))]
        n = np.array([q[0] - cx, q[1] - cyy, 0.0])
        n /= max(np.linalg.norm(n), 1e-9)
        if what == "buckle":
            _buckle(kit, q, n, buckle, color, size=(0.024, 0.022))
        elif pouch is not None:
            rot = math.atan2(-n[0], n[1])
            box = _box("deckbox", q + n * 0.016 + np.array([0.0, 0.0, -0.030]), (0.024, 0.060, 0.080), rot_z=rot)
            kit.add(box.weights(M.w_leg(side)), pouch, "cloth", **_pouch_style(pouch))
    kit.cover_legs(z - width / 2, z + width / 2)


def bracer(kit, color, side="r", x0=0.43, x1=0.57, trim=(0.90, 0.72, 0.30), disk=(0.20, 0.21, 0.26),
           glow=(0.95, 0.55, 0.20), ease=0.016):
    """Armoured forearm guard carrying a compact duel-disk plate: a hard shell with raised rims, segment
    lines, and a round disk with a lit ring on the back of the forearm."""
    sh = M.solidify(_sleeve(kit, f"band_bracer_{side}", side, x0, x1, ease), 0.005)
    kit.add(sh, color, "cloth", made=0.72, gloss=[("u", 0.20, 0.05, 0.40), ("u", 0.92, 0.03, 0.22)], wrap=True, dims=(0.30, x1 - x0), hem=[(0.10, trim)], top=[(0.10, trim)],
            seams=[("v", 0.38, None, None), ("v", 0.62, None, None)])
    for x in (x0 + 0.006, x1 - 0.006):
        rim = M.solidify(_sleeve(kit, f"band_rim_{side}", side, x - 0.006, x + 0.006, ease + 0.006), 0.003)
        kit.add(rim, trim, "cloth", finish="metal")
    # the disk: a low cylinder on the back of the forearm (+z in the T-pose design space), a lit ring round it
    b = kit.body
    s = 1.0 if side == "l" else -1.0
    xm = 0.5 * (x0 + x1)
    top = b.arm_ring(xm, ease + 0.006, n=24, side=s)
    c = top[int(np.argmax(top[:, 2]))].copy()
    for name, r, h0, h1, col in (("band_disk", 0.040, 0.000, 0.010, disk), ("band_diskring", 0.030, 0.010, 0.0125, glow),
                                 ("band_diskhub", 0.016, 0.0125, 0.016, color)):
        rings = [M.ring(c + (0, 0, h), (1, 0, 0), (0, 1, 0), r * k, r * k, 24) for h, k in ((h0, 1.0), (h1, 0.94))]
        p = M.loft(f"{name}_{side}", None, np.array(rings), closed=True, cap0=True, cap1=True, outline=0.6)
        kit.add(p.weights(M.w_arm(side)), col, "cloth", finish=None if col is glow else "metal")
    kit.cover_arms(x0, x1)


def pauldron(kit, color, trim=(0.90, 0.72, 0.30), side="l", plates=3, x0=0.176, x1=0.292, ease=0.007, stud=None, finish_="metal", spread=78.0):
    """A shoulder guard of overlapping plates: every lame starts under the one above it, stands off a little less and runs
    out into a blunt point on the outside of the arm; each has a raised metal rim. finish_: "metal" | None (leather)."""
    b = kit.body
    s = 1.0 if side == "l" else -1.0
    span = (x1 - x0) / (plates * 0.62 + 0.38)
    # what it sits on: the sleeve as it was cut, puff and folds and all
    ring = b.arm_ring(0.5 * (x0 + x1), 0.0, n=48, side=s)
    cy_, cz_ = float(ring[:, 1].mean()), float(ring[:, 2].mean())
    pts = [p.v[(p.v[:, 0] * s > x0 - 0.03) & (p.v[:, 0] * s < x1 + 0.05)] for p in kit.parts if p.name.startswith(f"sleeve_{side}")]
    pts = np.concatenate(pts) if pts else np.empty((0, 3))
    pr, pa, px = np.hypot(pts[:, 1] - cy_, pts[:, 2] - cz_), np.arctan2(pts[:, 1] - cy_, pts[:, 2] - cz_), pts[:, 0] * s

    def under(x, a):
        rr = b.arm_ring(x, 0.0, n=48, side=s)
        base = float(np.hypot(rr[:, 1] - cy_, rr[:, 2] - cz_).mean())
        if len(pr):
            w = np.exp(-((px - x) / 0.012) ** 2 - ((pa - a) / 0.22) ** 2)
            if w.sum() > 1e-3:
                near = w > 0.15 * w.max()
                return max(base, 0.5 * float((w * pr).sum() / w.sum()) + 0.5 * float(pr[near].max()))
        return base
    for k in range(plates - 1, -1, -1):
        a0 = x0 + span * 0.62 * k
        off = ease + 0.0065 * (plates - 1 - k)
        half = math.radians(spread * (1.0 - 0.07 * k))
        th = np.linspace(-half, half, 25)                        # 0 on top of the arm, + towards the back
        rows, rim = [], []
        for t in np.linspace(0.0, 1.0, 9):
            row = []
            for a in th:
                x = a0 + span * (t * (1.0 + 0.24 * math.cos(1.5 * a) ** 2 * (abs(a) < 1.04)) - 0.05 * t * (1.0 - math.cos(a)))
                # the root of the top plate dips to the shoulder seam: with the arm down it would stand up like a horn
                dip = (0.020 * (1.0 - t) ** 2 if k == 0 else 0.0)
                edge_ = (abs(a) / half) ** 4                      # the plate's front and back edges close in on the sleeve
                rad = under(x, a) + (off - dip) * (1.0 - 0.75 * edge_) + 0.0060 * math.sin(math.pi * min(1.0, 0.25 + 0.75 * t)) * (1.0 - edge_)
                row.append([s * x, cy_ + math.sin(a) * rad, cz_ + math.cos(a) * rad])
            rows.append(row if s > 0 else row[::-1])
        g = np.array(rows)
        p = M.solidify(M.loft(f"pauldron_{side}{k}", None, g, closed=False, us=np.linspace(0, 1, 25)).weights(M.w_arm(side)), 0.0045)
        st = dict(dims=(0.24, span), edge=[(0.030, trim)], hem=[], top=[(0.16, trim)], gloss=[("v", 0.62, 0.05, 0.34)], made=0.95 if finish_ else 0.10,
                  shade=dict(bottom=(0.012, 0.45)))
        # v runs from the root (0) to the free edge (1): find out which end the loft put on top
        kit.add(p, color, "cloth", cells=(1, 1), **st)
        r = np.array([g[-1][i] for i in range(25)])
        out = r - np.array([0.0, float(r[:, 1].mean()), float(r[:, 2].min())])
        out[:, 0] = 0.0
        out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
        tube = M.tube(f"pauldron_rim_{side}{k}", None, r + out * 0.001, 0.0034, n=8)
        kit.add(tube.weights(M.w_arm(side)), trim, "cloth", finish="metal")
        if stud is not None:
            for i in (4, 20):
                q = g[5][i]
                n = q - np.array([q[0], float(g[5][:, 1].mean()), float(g[5][:, 2].min())])
                n /= max(np.linalg.norm(n), 1e-9)
                e = np.array([1.0, 0.0, 0.0])
                rg = [M.ring(q + n * d, e, np.cross(n, e), 0.0062 * f, 0.0062 * f, 12) for d, f in ((0.000, 1.0), (0.004, 1.0), (0.007, 0.6))]
                kit.add(M.loft("pauldron_stud", None, np.array(rg), closed=True, cap1=True, outline=0.5).weights(M.w_arm(side)), stud, "cloth", finish="metal")


def _wave(a):
    """Hanging cloth: broad round crests, narrow valleys (-1..1)."""
    return 2.0 * (0.5 + 0.5 * np.sin(a)) ** 0.6 - 1.0


def waistcape(kit, color, lining=None, trim=(0.90, 0.72, 0.30), at=(70.0, 290.0), z=1.000, length=0.42, front=0.55, flare=0.060, ease=0.036, waves=8.0, motif=None,
              prefix="coattail"):
    """Cloth hung from the belt round the back and the hips, open at the front. at: from / to (degrees round the body, 180 the
    back); front: how long its front corners are against the back (the hem sweeps down); it falls in waves and swings on the
    hem chains."""
    b = kit.body
    n, m = 97, 22
    th = np.radians(np.linspace(at[0], at[1], n))
    u = np.linspace(-1.0, 1.0, n)
    ln = length * (front + (1.0 - front) * np.cos(0.5 * np.pi * u) ** 0.8)
    g = np.empty((m, n, 3))
    for r, t in enumerate(np.linspace(0.0, 1.0, m)):
        zz = z - ln * t
        P0 = np.array([b.torso_ring(max(q, 0.875), ease, theta=[a])[0] for q, a in zip(zz, th)])
        P0[:, 2] = zz
        if r < 14:
            P0 = _over_layers(kit, P0, 0.006)
        g[r] = P0
    cy = b.centre_y(0.90)
    rr = np.hypot(g[..., 0], g[..., 1] - cy)
    from scipy import ndimage
    rr = ndimage.gaussian_filter(np.maximum.accumulate(rr, axis=0), (1.0, 2.0), mode="nearest")
    t = np.linspace(0.0, 1.0, m)[:, None]
    rr = rr + flare * t ** 1.2 + (0.006 + 0.022 * t) * _wave(u[None] * np.pi * waves + 0.6 + 0.9 * np.sin(2.3 * u[None]) + 0.5 * t) * t ** 0.4
    g[..., 0], g[..., 1] = np.sin(th)[None] * rr, cy - np.cos(th)[None] * rr
    w = M.w_hips(0.93, 0.70, 0.55)
    p = M.loft("waistcape", None, g, closed=False, vs=np.linspace(1.0, 0.0, m)).weights(w)
    hang(p, prefix, 0.93, 0.93 - (z - length), share=0.65)
    kit.cloth_prefixes.add(prefix)
    q = M.Part("waistcape_lining", None, p.v - M.vertex_normals(p.v, p.f) * 0.0065, [tuple(reversed(f)) for f in p.f], p.uv.copy(), outline=0.0)
    q.w = {k: a.copy() for k, a in p.w.items()}
    # painted shade down in the folds, where the wave dips
    depth = _wave(u * np.pi * waves + 0.6 + 0.9 * np.sin(2.3 * u))
    low = [i for i in range(1, n - 1) if depth[i] < depth[i - 1] and depth[i] <= depth[i + 1]]
    folds = [(i / (n - 1), 0.10, i / (n - 1) + 0.004, 0.80) for i in low]
    st = dict(dims=(0.80, length), edge=[(0.012, trim)], hem=[(0.030, trim), (0.018, color), (0.010, trim)], shade=dict(under=[(0.94, 0.030, 0.55)], spots=[(i / (n - 1), 0.34, 0.022, 0.30, 0.62) for i in low]), stitch=[("v", 0.965, None, None)], made=0.10)
    st["lines"] = [f for f in folds if 0.03 < f[0] < 0.97]
    if motif:
        st["motif"] = motif
    kit.add(p, color, "cloth", cells=(2, 2), **st)
    kit.add(q, lining or P.shade(color, v=0.55), "cloth", cells=(1, 1), made=0.25)


def chain(kit, color=(0.80, 0.82, 0.86), a0=-28.0, a1=-105.0, z=0.985, drop=0.085, links=17, size=0.0092):
    """A chain slung from the belt over one hip: interlocking oval links along a hanging curve."""
    b = kit.body
    t = np.linspace(0.0, 1.0, 120)
    th = np.radians(a0 + (a1 - a0) * t)
    zs = z - drop * 4.0 * t * (1.0 - t)
    C = np.array([b.torso_ring(max(q, 0.875), 0.036, theta=[a])[0] for q, a in zip(zs, th)])
    C[:, 2] = zs
    C = _over_layers(kit, C, 0.009)
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))])
    for i in range(links):
        f = (i + 0.5) / links * d[-1]
        c = np.array([np.interp(f, d, C[:, k]) for k in range(3)])
        e = np.array([np.interp(f + 0.004, d, C[:, k]) - np.interp(f - 0.004, d, C[:, k]) for k in range(3)])
        e /= max(np.linalg.norm(e), 1e-9)
        n = np.array([c[0], c[1] - b.centre_y(0.95), 0.0])
        n -= e * float(n @ e)
        n /= max(np.linalg.norm(n), 1e-9)
        side = np.cross(e, n)
        w = side if i % 2 else 0.35 * side + 0.94 * n
        q = np.linspace(0.0, 2 * np.pi, 15)
        path = c + np.outer(np.cos(q) * 0.72 * d[-1] / links, e) + np.outer(np.sin(q) * size * 0.62, w)
        kit.add(M.tube("chain", None, path, 0.0021, n=6, cap0=False, cap1=False, outline=0.5).weights(M.w_hips(0.93, 0.70, 0.55)), color, "cloth", finish="metal")


GARMENTS = dict(pauldron=pauldron, waistcape=waistcape, chain=chain, top=top, skirt=skirt, pants=pants, legwear=legwear, shoes=shoes, collar=collar, bow=bow, tie=tie,
                belt=belt, tails=tails, band=band, gloves=gloves, cape=cape, scarf=scarf, emblem=emblem, buttons=buttons,
                strap=strap, legstrap=legstrap, bracer=bracer, boots=boots, wing_collar=wing_collar,
                panels=panels, cuffs=cuffs)
