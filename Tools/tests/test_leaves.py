"""The colour of cut-out leaves (Tools/dai/leaves.py): the same from afar as from near, and that of the ground they stand on."""

import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools"))
from dai import leaves  # noqa: E402

TEXTURES = ROOT / "DuelAcademyIsland" / "SourceAssets" / "Textures"


def read(path):
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"), np.float32) / 255.0


class Leaves(unittest.TestCase):
    def tuft(self):
        """Green blades a few texels wide on black."""
        a = np.zeros((64, 64, 4), np.float32)
        a[:, ::4] = a[:, 1::4] = (0.3, 0.5, 0.2, 1.0)
        return a

    def test_gaps_take_the_colour_of_the_leaves_around(self):
        a = self.tuft()
        b = leaves.spread(a)
        np.testing.assert_array_equal(b[..., 3], a[..., 3])
        np.testing.assert_allclose(b[..., :3], np.broadcast_to((0.3, 0.5, 0.2), (64, 64, 3)), atol=1e-6)
        self.assertLess(leaves.faded(a)[1], 0.40)
        self.assertAlmostEqual(leaves.faded(b)[1], 0.5, places=3)

    def test_whole_and_empty_textures_stay(self):
        for alpha in (0.0, 1.0):
            a = np.full((8, 8, 4), alpha, np.float32)
            self.assertIs(leaves.spread(a), a)

    def test_shipped_leaves_keep_their_colour_from_afar(self):
        """Every plant that is cut out of a texture, down to copies a 64th as large."""
        palette = json.loads((TEXTURES.parent / "Data" / "materials.json").read_text(encoding="utf-8"))
        plants = [n for n, m in palette.items() if m["kind"] == "pbr_foliage" and m.get("holes") is not False]
        self.assertGreater(len(plants), 10)
        for name in plants:
            a = read(TEXTURES / f"{palette[name]['base']}.png")
            for halvings in range(1, 7):
                with self.subTest(name, halvings=halvings):
                    self.assertLess(np.abs(leaves.faded(a, halvings) - leaves.full(a)).max(), 0.05)

    def test_no_paper_between_the_palm_leaves(self):
        """It was mixed into the fronds from afar, which made them pale."""
        for name in leaves.ON_PAPER:
            a = read(TEXTURES / "ThirdParty" / name / f"T_{name}_1_BC.png")
            self.assertLess((a[:, :180, :3].min(-1) > 0.9).mean(), 0.01, name)

    def test_shipped_grass_is_green(self):
        red, green, blue = leaves.full(read(TEXTURES / "ThirdParty" / "GrassClump_A" / "T_GrassClump_A_0_BC.png"))
        self.assertGreater(green, 1.1 * red)
        self.assertGreater(green, 0.43)
        self.assertLess(blue, 0.5 * green)

    def test_only_what_has_holes_is_tested_for_them(self):
        """A cut-out material without a hole costs the graphics card a look at the texture per pixel, for nothing; one with
        holes that is said to have none shows its whole card."""
        palette = json.loads((TEXTURES.parent / "Data" / "materials.json").read_text(encoding="utf-8"))
        wrong, whole = [], 0
        for name, spec in palette.items():
            if spec["kind"] not in ("pbr_foliage", "toon") or not (spec.get("masked") or "holes" in spec):
                continue
            path = TEXTURES / f"{spec.get('base')}.png"
            holes = path.is_file() and leaves.has_holes(path)
            whole += not holes
            if holes != (spec.get("holes") is not False):
                wrong.append(name)
        self.assertEqual(wrong, [])
        self.assertGreater(whole, 20)


if __name__ == "__main__":
    unittest.main()
