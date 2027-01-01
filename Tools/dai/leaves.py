"""The colour of cut-out leaves (Tools/dai/thirdparty.py saves their textures through here).

    python -m dai.leaves <file.png> ...     # (in Tools/) the same for textures that are there already, once

Two things go wrong with the colour textures of leaves as they are sold. What lies between the leaves is black, or grey, and
the smaller copies a graphics card reads from afar mix it into them: a tuft of grass got darker with every metre, until a
meadow was full of black spots. And a photographed blade of grass is far darker than the photographed lawn under it.
"""

from __future__ import annotations

import os
import sys

import numpy as np

CUT = 1.0 / 3.0         # alpha from which a texel counts as leaf (M_DA_PBRFoliage draws from 0.4: this is a little more)
# The leaves of these are modelled; their texture has no alpha, but white paper between what was cut out and laid on it.
ON_PAPER = ("PalmTree_A", "PalmTree_B")
WHITE = 0.85
# asset -> what its leaves are multiplied with (linear), so that they belong to the ground they stand on
GAIN = {"GrassClump_A": (1.55, 2.25, 0.95)}


def to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)


def spread(rgba, there=None):
    """(H, W, 4) 0..1 with the mean colour of the leaves around wherever there is none. Alpha stays. (The colour of the
    nearest leaf, as is usual, is that of its pale rim: it made the trees lighter and bluer with distance.) there: which texels are leaf, if the alpha does not say."""
    leaf = (rgba[..., 3] >= CUT if there is None else there).astype(np.float32)
    if leaf.all() or not leaf.any():
        return rgba
    sums = [(to_linear(rgba[..., :3]) * leaf[..., None], leaf)]                       # of blocks of 1, 2, 4 ... texels
    while min(sums[-1][1].shape) > 1 and not any(n % 2 for n in sums[-1][1].shape):
        sums.append(tuple(a[::2, ::2] + a[1::2, ::2] + a[::2, 1::2] + a[1::2, 1::2] for a in sums[-1]))
    colour, count = (a.sum((0, 1)) for a in sums[-1])
    colour = np.broadcast_to(colour / count, sums[-1][0].shape)
    for c, n in sums[-2::-1]:                                        # the smaller the block, the more it has to hold to count
        colour = (c + 4.0 * colour.repeat(2, 0).repeat(2, 1)) / (n[..., None] + 4.0)
    out = rgba.copy()
    out[leaf == 0, :3] = to_srgb(colour[leaf == 0])
    return out


def dressed(rgba, asset):
    """The texture of an asset's leaves as it is shipped."""
    out = spread(rgba, rgba[..., :3].min(-1) < WHITE if asset in ON_PAPER else None)
    if asset in GAIN:
        out = out.copy()
        out[..., :3] = to_srgb(to_linear(out[..., :3]) * np.array(GAIN[asset]))
    return out


def faded(rgba, halvings=4):
    """The mean colour (sRGB) of what is drawn of the texture's copy a 2^halvings-th as large."""
    k = 2 ** halvings
    h, w = rgba.shape[0] // k, rgba.shape[1] // k
    small = np.concatenate([to_linear(rgba[..., :3]), rgba[..., 3:]], 2)[:h * k, :w * k].reshape(h, k, w, k, 4).mean((1, 3))
    drawn = small[..., 3] >= CUT
    return to_srgb(small[drawn][:, :3].mean(0)) if drawn.any() else None


def full(rgba):
    """The mean colour (sRGB) of the leaves themselves."""
    return to_srgb(to_linear(rgba[rgba[..., 3] >= CUT][:, :3]).mean(0))


def has_holes(path):
    """Whether any of a texture is cut out."""
    from PIL import Image
    with Image.open(path) as im:
        return "A" in im.getbands() and im.getchannel("A").getextrema()[0] < 250


def main(paths):
    from PIL import Image
    for path in paths:
        asset = os.path.basename(os.path.dirname(path))
        a = np.asarray(Image.open(path).convert("RGBA"), np.float32) / 255.0
        b = dressed(a, asset)
        Image.fromarray((np.clip(b, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").save(path, optimize=True)
        print(f"{asset}: leaves {full(a).round(2)} -> {full(b).round(2)}, from afar {faded(a).round(2)} -> {faded(b).round(2)}")


if __name__ == "__main__":
    main(sys.argv[1:])
