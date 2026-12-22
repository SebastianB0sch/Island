"""
Cloth folds as height fields in a garment's own UV space.

One field drives both halves of a fold: the shell's vertices are pushed out along it (silhouette, cel shadow
edges that move with the light) and the texture painter shades it (paint.Atlas.paint, style key "relief": lit
slopes, sharp shadow side, dark valleys) - so painted and modelled folds always coincide.

A field is a list of folds built by the garment, which knows where its elbow, knee, waist or cuff sits:

  ridge   a fold along a curve: from (u0, v0) to (u1, v1), bowed sideways by `bow`; soft on its upper side,
          sharp underneath, fading out at both ends
  rings   compression folds: short ridges stacked across a bend, alternating left / right (elbow, knee, stacked
          trouser hems, pushed-up sleeves)
  hang    vertical flutes that open towards the hem (coat tails, capes)

Positions are UVs, sizes metres; dims = (metres round the part, metres along it). Heights are >= 0: folds stand
off the body, they never dip into the layer below.
"""

import numpy as np


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


class Folds:
    def __init__(self, dims, wrap=False, seed=0, keep=0.012):
        self.W, self.H = dims
        self.wrap = wrap
        self.items = []
        self.keep = keep                        # metres at both ends of v that stay flat (hems, seams)
        self.rng = np.random.default_rng(seed)

    # ------------------------------------------------------------------ building
    def ridge(self, u0, v0, u1, v1, amp=0.006, width=0.016, bow=0.0, sharp=0.35):
        """width: half width (m) of the soft side; the underside falls off `sharp` times as wide."""
        self.items.append(("ridge", u0, v0, u1, v1, amp, width, bow, sharp))
        return self

    def rings(self, u, v, span=0.30, n=4, gap=0.024, amp=0.006, width=0.013, side=0.0, tilt=0.22, jitter=0.25):
        """Stacked compression folds round (u, v): `span` = how far round the part each one reaches (u units);
        they lean alternately so they meet in the zigzag of a bent sleeve."""
        for k in range(n):
            o = k - (n - 1) / 2.0
            j = self.rng.uniform(-jitter, jitter, 4)
            s = 1.0 if k % 2 else -1.0
            half = 0.5 * span * (1.0 - 0.10 * abs(o)) * (1.0 + 0.4 * j[0])
            uc = u + s * span * 0.16 + side * o
            vc = v + (o * gap * (1.0 + 0.3 * j[1])) / self.H
            dv = s * tilt * half * self.W / self.H
            self.ridge(uc - half, vc - dv, uc + half, vc + dv, amp * (1.0 - 0.14 * abs(o)) * (1.0 + 0.4 * j[2]), width,
                       bow=0.010 * (1.0 + j[3]))
        return self

    def hang(self, n=7, amp=0.008, v0=0.0, v1=0.7, us=None, width=0.030, drift=0.02):
        """Flutes from the hem (v0) up to v1, opening downwards."""
        us = (np.arange(n) + 0.5) / n if us is None else np.asarray(us, np.float64)
        for u in us:
            j = self.rng.uniform(-1.0, 1.0, 4)
            top = v0 + (v1 - v0) * (0.72 + 0.28 * abs(j[0]))
            self.items.append(("flute", u + j[1] * 0.25 / max(len(us), 1), v0, u + j[1] * 0.25 / max(len(us), 1) + drift * j[2],
                               top, amp * (0.75 + 0.35 * abs(j[3])), width * (0.8 + 0.3 * abs(j[2])), 0.0, 0.45))
        return self

    # ------------------------------------------------------------------ evaluation
    def __call__(self, U, V):
        U, V = np.asarray(U, np.float64), np.asarray(V, np.float64)
        out = np.zeros(np.broadcast(U, V).shape)
        for kind, u0, v0, u1, v1, amp, width, bow, sharp in self.items:
            du = U - 0.5 * (u0 + u1)
            if self.wrap:
                du = (du + 0.5) % 1.0 - 0.5
            x, y = du * self.W, (V - 0.5 * (v0 + v1)) * self.H
            ax, ay = (u1 - u0) * self.W, (v1 - v0) * self.H
            L = max(np.hypot(ax, ay), 1e-6)
            tx, ty = ax / L, ay / L
            s = (x * tx + y * ty) / (0.5 * L)                   # -1 .. 1 along the fold
            d = -x * ty + y * tx                                  # across it, + on its left side
            if kind == "flute":
                d = -d                                            # the soft side of a flute faces the light as well
            elif tx < 0:
                d = -d
            d = d + bow * (s * s - 1.0)
            if kind == "ridge":
                k = np.clip(1.0 - s * s, 0.0, 1.0)
                w = width * (0.45 + 0.55 * k)
                prof = np.where(d > 0, 1.0 - _smooth(d / w), 1.0 - _smooth(-d / (w * sharp)))
                h = amp * k ** 0.75 * prof
            else:
                t = np.clip(0.5 * (s + 1.0), 0.0, 1.0)            # 0 at the hem .. 1 where it dies out
                k = np.clip(1.0 - t, 0.0, 1.0) ** 0.8 * (s < 1.0)
                w = width * (0.35 + 0.65 * k)
                prof = np.where(d > 0, 1.0 - _smooth(d / w), 1.0 - _smooth(-d / (w * sharp)))
                h = amp * k * prof
            out = np.maximum(out, h) + 0.35 * np.minimum(out, h)    # crossing folds merge instead of piling up
        edge = np.minimum(V, 1.0 - V) * self.H
        keep = _smooth(edge / max(self.keep, 1e-4)) if self.keep else 1.0
        return out * (np.maximum(keep, 0.0) if not any(i[0] == "flute" for i in self.items)
                      else np.where(V > 0.5, keep, 1.0))

    def push(self, part, scale=1.0):
        """Displace a loft's vertices along its normals."""
        from .mesh import vertex_normals
        if not self.items:
            return part
        n = vertex_normals(part.v, part.f)
        part.v = part.v + n * (self(part.uv[:, 0], part.uv[:, 1]) * scale)[:, None]
        return part

    def shading(self, U, V, px):
        """(shadow, core, light) masks 0..1 of the field, lit from above and a little from the left; px: metres per
        texel. Shadows have the hard edge of cel-painted cloth, the light side is soft."""
        from scipy.ndimage import gaussian_filter, uniform_filter
        h = self(U, V).astype(np.float32)
        gv, gu = np.gradient(h)
        gu /= self.W / h.shape[1]
        gv /= -self.H / h.shape[0]
        lit = -0.45 * gu - 0.95 * gv                               # > 0: the slope faces the light (up = +v)
        broad = uniform_filter(h, max(3, int(0.022 / px)), mode="nearest")
        valley = np.clip((broad - h) / 0.0035, 0.0, 1.0) * (broad > 2e-4)
        shadow = _smooth((-lit - 0.16) / 0.10)
        core = _smooth((-lit - 0.52) / 0.16)
        light = gaussian_filter(_smooth((lit - 0.10) / 0.22), max(0.6, 0.0012 / px))
        return shadow.astype(np.float32), np.maximum(core, valley * 0.35).astype(np.float32), light.astype(np.float32)
