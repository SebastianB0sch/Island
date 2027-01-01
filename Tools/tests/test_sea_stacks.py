"""The sea stacks (terrain.sea_stack): weathered rock, not flower pots; and what stands on them."""
import json
import math
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Tools"))

from dai import config as C  # noqa: E402

SOURCE = REPO / "DuelAcademyIsland" / "SourceAssets"


class SeaStackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with Image.open(SOURCE / "Heightmap" / "T_IslandHeight16.png") as im:
            cls.h = np.asarray(im).astype(float) / 65535.0 * (C.HEIGHT_MAX - C.HEIGHT_MIN) + C.HEIGHT_MIN
        cls.sp = C.WORLD_SIZE / (len(cls.h) - 1)

    def ground(self, x, y):
        c, r = (np.asarray(x) + C.HALF) / self.sp, (C.HALF - np.asarray(y)) / self.sp
        return self.h[np.round(r).astype(int), np.round(c).astype(int)]

    def test_outline_and_summit_are_uneven(self):
        a = np.linspace(0.0, 2.0 * math.pi, 72, endpoint=False)
        for sx, sy, r, top in C.SEA_STACKS:
            with self.subTest((sx, sy)):
                d = np.arange(0.0, 1.6 * r, 0.5)[:, None]
                h = self.ground(sx + d * np.cos(a), sy + d * np.sin(a))
                foot = d[np.argmax(h < 0.0, axis=0), 0]                     # how far out the sea begins, all round
                self.assertGreater(float(foot.std() / foot.mean()), 0.03)
                inner = self.ground(sx + 0.3 * r * np.cos(a), sy + 0.3 * r * np.sin(a))
                self.assertGreater(float(np.ptp(inner)), 0.12 * top, "one side of the summit has come down")
                self.assertGreater(float(h.max()), 0.85 * top)
                self.assertLess(float(h.max()), 1.15 * top)

    def test_plants_and_boulders_stand_on_them(self):
        layout = json.loads((SOURCE / "Data" / "layout.json").read_text(encoding="utf-8"))
        seen = 0
        for name, group in layout["instances"].items():
            for it in group["items"]:
                x, y, z = it[0] / 100.0, -it[1] / 100.0, it[2] / 100.0
                if any(math.hypot(x - sx, y - sy) < 1.8 * r for sx, sy, r, _top in C.SEA_STACKS):
                    seen += 1
                    near = self.ground(x + np.array([0, 2, -2, 0, 0]), y + np.array([0, 0, 0, 2, -2]))
                    self.assertLess(z, float(near.max()) + 0.5, f"{name} at {x:.0f}, {y:.0f} hangs in the air")
        self.assertGreater(seen, 20)


if __name__ == "__main__":
    unittest.main()
