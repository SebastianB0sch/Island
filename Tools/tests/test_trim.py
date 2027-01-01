"""Leaf cards cut to the shape of their leaves (Tools/dai/trim.py)."""

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools" / "worldtest")]
import fbx  # noqa: E402
import island  # noqa: E402
import views  # noqa: E402
from dai import trim  # noqa: E402

SOURCE = ROOT / "DuelAcademyIsland" / "SourceAssets"


def alpha_of(name):
    from PIL import Image
    with Image.open(SOURCE / "Textures" / "ThirdParty" / name / f"T_{name}_1_BC.png") as im:
        return np.asarray(im.getchannel("A"), np.float32) / 255.0


def inside(shape, points):
    """Whether points lie in a polygon cut into triangles."""
    out = np.zeros(len(points), bool)
    for t in trim.triangles(shape):
        a, b, c = shape[t]
        out |= np.all([(q[0] - p[0]) * (points[:, 1] - p[1]) - (q[1] - p[1]) * (points[:, 0] - p[0]) >= -1e-9
                       for p, q in ((a, b), (b, c), (c, a))], 0)
    return out


class Outlines(unittest.TestCase):
    def test_triangles_fill_the_polygon(self):
        shape = np.array([(0, 0), (1, 0), (1, 1), (0.5, 0.4), (0, 1)], float)
        t = trim.triangles(shape)
        self.assertEqual(len(t), 3)
        self.assertAlmostEqual(sum(trim.area(shape[k]) for k in t), trim.area(shape))

    def test_a_simpler_outline_only_grows(self):
        cells = np.zeros((32, 32), bool)
        y, x = np.mgrid[:32, :32]
        cells[(x - 15) ** 2 + (y - 15) ** 2 < 120] = True
        p, part = trim.outline(cells)
        self.assertAlmostEqual(trim.area(p), part.mean())
        q = trim.simplified(p, 6)
        self.assertLessEqual(len(q), 6)
        self.assertTrue(inside(q, p).all())
        self.assertTrue(((q >= 0) & (q <= 1)).all())

    def test_no_leaf_is_cut_off(self):
        for name in ("BroadTree_A", "BroadTree_B", "PineTree_A", "Bush_B"):
            a = alpha_of(name)
            shape = trim.simplified(trim.outline(trim.covered(a))[0], trim.CORNERS[f"SM_{name}"])
            y, x = np.nonzero(a >= trim.CUT)
            at = np.stack([(x + 0.5) / a.shape[1], 1 - (y + 0.5) / a.shape[0]], 1)
            self.assertGreater(inside(shape, at).mean(), 0.9999, name)
            self.assertLess(trim.area(shape), 0.7, name)

    def test_a_card_keeps_its_place_and_its_side(self):
        verts = np.array([(0, 0, 0), (2, 0, 0), (2, 0, 3), (0, 0, 3)], float)
        tris, uv = np.array([(0, 1, 2), (0, 2, 3)]), np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float)
        up = np.tile((0.0, -1.0, 0.0), (2, 3, 1))
        shape = np.array([(0.5, 0), (1, 0.5), (0.5, 1), (0, 0.5)])
        for flip in (False, True):
            t = tris[:, ::-1] if flip else tris
            t2, uv2, n2, v2 = trim.trimmed(t, uv[t], up, verts, shape)
            np.testing.assert_allclose(v2[t2], np.stack([uv2[..., 0] * 2, 0 * uv2[..., 0], uv2[..., 1] * 3], -1))
            face = np.cross(v2[t2[0, 1]] - v2[t2[0, 0]], v2[t2[0, 2]] - v2[t2[0, 0]])
            self.assertEqual(face[1] > 0, flip)
            self.assertEqual(n2.shape, (2, 3, 3))

    def test_trimmed_cards_are_not_trimmed_again(self):
        verts, t = np.eye(3), np.array([(0, 1, 2)] * 2)
        with self.assertRaises(ValueError):
            trim.cards(t, np.tile([(0.5, 0), (1, 0.5), (0, 0.5)], (2, 1, 1)), verts)


class Shipped(unittest.TestCase):
    def test_trees_are_trimmed(self):
        for name, corners in trim.CORNERS.items():
            part = next(p for p in fbx.read(SOURCE / "Meshes" / "Props" / f"{name}.fbx") if not p.hull)
            uv = part.uvs[part.slot == part.slots.index(f"MT_{name[3:]}_1")]
            (ax, ay), (bx, by) = (uv[:, 1] - uv[:, 0]).T, (uv[:, 2] - uv[:, 0]).T
            twice = ax * by - ay * bx
            cards = len(uv) / (corners - 2)
            self.assertEqual(cards, int(cards), name)
            self.assertLess(np.abs(twice).sum() / 2 / cards, 0.7, f"{name}: cards cover more than their leaves; python -m dai.trim {name}")

    def test_few_looks_through_leaves(self):
        """What the graphics card looks up of leaf cards per pixel in the forest."""
        world = island.load()
        self.assertIn("MT_BroadTree_A_1", world.leaves)
        view = next(v for v in views.tour(world) if v.name == "forest")
        seen = world.scene.layers(view.eye, view.axes, view.fov, (160, 90), mask=island.SEEN).mean()
        self.assertGreater(seen, 0.5)
        self.assertLess(seen, 1.5)                               # (2.2 with whole rectangles)


if __name__ == "__main__":
    unittest.main()
