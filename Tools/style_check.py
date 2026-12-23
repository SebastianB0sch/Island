"""
How close is the cast to the drawn style it is modelled after? Measures the drawings and the models the same way.

    python Tools/cast_turnaround.py jaden syrus chazz alexis bastion zane --out-dir out --keep out/shots
    python Tools/style_check.py out/shots [--before old/shots] [--json out.json]

Compared are the hair and skin of the reference portraits (DuelAcademyIsland/Content/Data/Portraits/<id>_face.png) with
the head shots <id>_<view>.png of cast_turnaround.py (--view, default 35: the drawings are three-quarter views). Hair is found by its colours (SEEDS), so every number is about
the hair alone and independent of the picture's size:

  points   sharp corners of the outline per head: spikes against a smooth cap
  solid    area over the area of the convex hull: 1 a bowl, lower the deeper the outline is cut
  noise    how far the pixels stray from their own three flat tones (Lab): drawn hair is flat, painted strands are not
  hair dE  colour distance (CIE76) of the average hair colour to the drawing's; skin dE the same for the face

The drawings are cropped action poses with an open mouth and wind in the hair, the models stand still, so `points` and `solid`
only tell a cap from a spiky head; judge the shapes by eye. The colour columns and `noise` compare directly.
"""

import argparse
import json
import os

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORTRAITS = os.path.join(ROOT, "DuelAcademyIsland", "Content", "Data", "Portraits")
IDS = ("jaden", "syrus", "chazz", "alexis", "bastion", "zane")
SIZE = 512


def lab(rgb):
    c = np.asarray(rgb, np.float64) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]).T / (0.9505, 1.0, 1.089)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def hue(L):
    return np.degrees(np.arctan2(L[..., 2], L[..., 1])) % 360, np.hypot(L[..., 1], L[..., 2])


def _near(h, a, b):
    return ((h - a) % 360) <= ((b - a) % 360)


# id -> predicate over (lightness, hue, chroma): the hair's tones, in the drawing and on the model
def hair_mask(cid, L):
    h, c = hue(L)
    l = L[..., 0]
    if cid == "jaden":
        return _near(h, 30, 78) & (c > 11) & (l > 10) & (l < 80) & ~((l > 72) & (c < 45))
    if cid == "syrus":
        return _near(h, 185, 262) & (c > 9) & (l > 30)
    if cid == "alexis":
        return _near(h, 68, 105) & (c > 17) & (l > 25) & ~((l > 80) & (c < 32))
    if cid == "zane":
        return _near(h, 195, 268) & (c > 6) & (l > 8) & (l < 62)
    return (c < 17) & (l > 1.5) & (l < 62)                          # chazz, bastion: near-neutral darks


def load(path, backdrop):
    im = Image.open(path).convert("RGBA")
    a = np.asarray(im, np.float64)
    rgb, alpha = a[..., :3], a[..., 3] > 128
    if backdrop:                                                    # the portraits stand on the UI's panel colour
        bg = np.median(np.concatenate([rgb[:12].reshape(-1, 3)]), axis=0)
        alpha = np.abs(rgb - bg).max(-1) > 10
    return rgb, alpha


def head_of(cid, rgb, alpha, ref):
    """(hair mask, its Lab pixels, skin colour) of the head in a picture, scaled so the hair's area is comparable."""
    from scipy import ndimage
    L = lab(rgb)
    m = hair_mask(cid, L) & alpha
    h, c = hue(L)
    skin = alpha & _near(h, 25, 80) & (L[..., 0] > 76) & (c > 8) & (c < 40)
    lab_, n = ndimage.label(ndimage.binary_opening(skin, iterations=2))
    H = rgb.shape[0]
    mid = [i for i in range(1, n + 1) if (lab_ == i).sum() > 0.004 * skin.size]
    top = min(mid, key=lambda i: np.nonzero(lab_ == i)[0].mean() + 0.8 * abs(np.nonzero(lab_ == i)[1].mean() - rgb.shape[1] * 0.5)) if mid else None
    tone = np.median(L[lab_ == top], axis=0) if top else np.array([np.nan] * 3)
    chin = np.percentile(np.nonzero(lab_ == top)[0], 97) if top else 0.7 * H
    m[int(chin):] = False                                           # clothes and what hangs on them stay out
    m = ndimage.binary_closing(m, iterations=2) & alpha
    parts, n = ndimage.label(m)
    if not n:
        return None
    m = parts == 1 + int(np.argmax(ndimage.sum(m, parts, range(1, n + 1))))
    return m, L, tone


def outline(mask, n=360):
    """The mask's outer contour as n evenly spaced points (Moore tracing), in units of the square root of its area."""
    from scipy import ndimage
    m = np.pad(ndimage.binary_fill_holes(mask), 2)
    m = ndimage.binary_opening(m, np.ones((3, 3)))              # no part thinner than three pixels
    lab_, k = ndimage.label(m)
    m = lab_ == 1 + int(np.argmax(ndimage.sum(m, lab_, range(1, k + 1))))
    y0 = int(np.argmax(m.any(1)))
    x0 = int(np.argmax(m[y0]))
    nb = [(0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1)]
    p, d, pts, first = (y0, x0), 3, [], None
    for _ in range(20000):
        for i in range(8):
            q = (d + 5 + i) % 8
            y, x = p[0] + nb[q][0], p[1] + nb[q][1]
            if m[y, x]:
                break
        if (p, q) == first:                                         # leaving the start the same way again: once around
            break
        first = first or (p, q)
        pts.append(p)
        p, d = (y, x), q
    P = np.array(pts, np.float64)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.concatenate([P, P[:1]]), axis=0), axis=1))])
    q = np.linspace(0, s[-1], n, endpoint=False)
    P = np.concatenate([P, P[:1]])
    return np.stack([np.interp(q, s, P[:, i]) for i in (1, 0)], axis=1) / np.sqrt(m.sum()), m


def points(P, reach=0.10, sharp=75.0):
    """Corners of the outline that stick out with an angle below `sharp` degrees over `reach` head sizes."""
    s = np.linalg.norm(np.roll(P, -1, axis=0) - P, axis=1).mean()
    k = max(2, int(round(reach / s)))
    a, b = np.roll(P, k, axis=0) - P, np.roll(P, -k, axis=0) - P
    ang = np.degrees(np.arccos(np.clip((a * b).sum(1) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-9), -1, 1)))
    out = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    sign = np.sign(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - P[:, 1] * np.roll(P[:, 0], -1)))
    tip = (ang < sharp) & (out * sign < 0)
    best = [i for i in np.nonzero(tip)[0] if ang[i] <= ang[(np.arange(i - k, i + k + 1)) % len(P)].min() + 1e-9]
    return len(best)


def tones(px, k=3, it=12):
    """RMS distance (Lab) of the pixels to their own k mean tones."""
    rng = np.random.default_rng(0)
    px = px[rng.permutation(len(px))[:20000]]
    c = np.quantile(px, np.linspace(0.15, 0.85, k), axis=0)
    for _ in range(it):
        i = np.argmin(((px[:, None] - c[None]) ** 2).sum(-1), axis=1)
        c = np.array([px[i == j].mean(0) if (i == j).any() else c[j] for j in range(k)])
    return float(np.sqrt(((px - c[i]) ** 2).sum(-1).mean()))


def measure(cid, path, ref=False):
    from scipy import ndimage
    from scipy.spatial import ConvexHull
    rgb, alpha = load(path, ref)
    m, L, skin = head_of(cid, rgb, alpha, ref)
    # both at one size, or the finer picture has the finer texture
    P, m2 = outline(m)
    inner = ndimage.binary_erosion(m, iterations=3)
    px = L[inner if inner.sum() > 500 else m]
    hull = ConvexHull(P)
    area = 0.5 * abs(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - P[:, 1] * np.roll(P[:, 0], -1)))
    return dict(points=points(P), solid=round(area / hull.volume, 3), noise=round(tones(px), 2), hair=[round(float(v), 1) for v in px.mean(0)],
                skin=[round(float(v), 1) for v in skin]), m


def triangle(shot, ref=False):
    """(width of the hair at eye-to-jaw height) / (its width a quarter down from the crown): 1 a bowl, more a triangle."""
    rgb, alpha = load(shot, ref)
    m, _, _ = head_of("syrus", rgb, alpha, ref)
    ys = np.nonzero(m.any(1))[0]
    y0, y1 = ys[0], ys[-1]
    w = [np.ptp(np.nonzero(m[y])[0]) if m[y].any() else 0 for y in range(y0, y1 + 1)]
    return round(max(w[len(w) // 2:]) / max(w[int(0.25 * len(w))], 1), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("shots")
    ap.add_argument("--before", default=None)
    ap.add_argument("--view", type=int, default=35, help="which head shot: 35 (the drawings are three-quarter views), 0, 90")
    ap.add_argument("--json", default=None)
    ap.add_argument("--masks", default=None, help="write the hair masks here, to see what was measured")
    a = ap.parse_args()
    rep = {}
    sets = [("drawing", None)] + ([("before", a.before)] if a.before else []) + [("model", a.shots)]
    for cid in IDS:
        row = {}
        for name, folder in sets:
            path = os.path.join(folder, f"{cid}_{a.view}.png") if folder else os.path.join(PORTRAITS, f"{cid}_face.png")
            if not os.path.exists(path):
                continue
            row[name], m = measure(cid, path, ref=folder is None)
            if a.masks:
                os.makedirs(a.masks, exist_ok=True)
                Image.fromarray((m * 255).astype(np.uint8)).save(os.path.join(a.masks, f"{cid}_{name}.png"))
        d = row["drawing"]
        for name in row:
            row[name]["hair_dE"] = round(float(np.linalg.norm(np.subtract(row[name]["hair"], d["hair"]))), 1)
            row[name]["skin_dE"] = round(float(np.linalg.norm(np.subtract(row[name]["skin"], d["skin"]))), 1)
        rep[cid] = row
    print(f"{'':9s}{'':9s} points  solid  noise  hair dE  skin dE")
    for cid, row in rep.items():
        for name, r in row.items():
            print(f"{cid:9s}{name:9s} {r['points']:6d}  {r['solid']:.2f}  {r['noise']:5.1f}  {r['hair_dE']:7.1f}  {r['skin_dE']:7.1f}")
    print("\nmean distance to the drawing")
    for name, _ in sets[1:]:
        rows = [(r["drawing"], r[name]) for r in rep.values() if name in r]
        print(f"{name:9s} points {np.mean([abs(x['points'] - y['points']) for x, y in rows]):.1f}  solid {np.mean([abs(x['solid'] - y['solid']) for x, y in rows]):.3f}  "
              f"noise {np.mean([abs(x['noise'] - y['noise']) for x, y in rows]):.2f}  hair dE {np.nanmean([y['hair_dE'] for _, y in rows]):.1f}  "
              f"skin dE {np.nanmean([y['skin_dE'] for _, y in rows]):.1f}")
    for name, folder in sets:
        p = os.path.join(folder, "syrus_0.png") if folder else os.path.join(PORTRAITS, "syrus.png")
        if os.path.exists(p):
            print(f"{name:9s} Syrus: hair at the jaw / near the crown = {triangle(p, ref=folder is None)}")
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(rep, fh, indent=1)


if __name__ == "__main__":
    main()
