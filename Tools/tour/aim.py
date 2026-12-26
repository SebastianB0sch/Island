"""Suggest tour cameras that really look at water: places beside the waterline nearest to a point, facing out.

    python aim.py shore X Y [--back M] [--along DEG]     X, Y in Unreal cm: the nearest waterline, seen from the bank
    python aim.py river ID T [--back M] [--side M]       T = 0..1 along a river of water.json, looking upstream

Prints a shot (Unreal cm / degrees) to paste into a tour file."""
import argparse
import json
import math
import os

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS = os.path.join(ROOT, "DuelAcademyIsland", "SourceAssets")
MIN_CM, SIZE_CM = -153600.0, 307200.0


def shore():
    """Distance into the water (m, 0 on land) with its grid step (cm); row 0 is the smallest Unreal y."""
    a = np.asarray(Image.open(os.path.join(ASSETS, "Textures", "T_WaterShore.png")).convert("RGBA"), np.float32) / 255.0
    return a[..., 1] * 40.0, SIZE_CM / a.shape[0]


def at(name, x, y, yaw, pitch, height):
    print(json.dumps(dict(name=name, pos=[round(x), round(y), height], yaw=round(yaw), pitch=pitch, hour=11, above_ground=True)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("shore", "river"))
    p.add_argument("args", nargs=2)
    p.add_argument("--back", type=float, default=5.0, help="metres from the waterline / upstream distance looked at")
    p.add_argument("--side", type=float, default=0.0, help="river: metres beside the middle of the stream")
    p.add_argument("--along", type=float, default=0.0, help="shore: degrees turned from straight out to along the shore")
    p.add_argument("--height", type=float, default=170.0)
    p.add_argument("--pitch", type=float, default=-10.0)
    a = p.parse_args()
    if a.what == "river":
        data = json.load(open(os.path.join(ASSETS, "Data", "water.json"), encoding="utf8"))
        pts = next(r for r in data["rivers"] if r["id"] == a.args[0])["points"]
        i = int(float(a.args[1]) * (len(pts) - 1))
        q, up = pts[i], pts[max(0, i - 12)]
        d = math.atan2(up[1] - q[1], up[0] - q[0])
        x, y = q[0] - math.sin(d) * a.side * 100.0, q[1] + math.cos(d) * a.side * 100.0
        x, y = x - math.cos(d) * a.back * 100.0, y - math.sin(d) * a.back * 100.0
        at(f"river_{a.args[0]}", x, y, math.degrees(math.atan2(up[1] - y, up[0] - x)), a.pitch, a.height)
        return
    dist, step = shore()
    x0, y0 = map(float, a.args)
    rows, cols = np.nonzero((dist > 0.3) & (dist < 2.5))
    xs, ys = MIN_CM + (cols + 0.5) * step, MIN_CM + (rows + 0.5) * step
    i = int(np.argmin((xs - x0) ** 2 + (ys - y0) ** 2))
    gy, gx = np.gradient(dist)
    r, c = rows[i], cols[i]
    box = np.s_[max(0, r - 6):r + 7, max(0, c - 6):c + 7]
    out = math.atan2(gy[box].mean(), gx[box].mean())          # the way the water gets deeper
    at("shore", xs[i] - math.cos(out) * a.back * 100.0, ys[i] - math.sin(out) * a.back * 100.0,
       math.degrees(out) + a.along, a.pitch, a.height)


if __name__ == "__main__":
    main()
