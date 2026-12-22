"""Turn frames recorded by `duel_runner ... ui N DIR` into PNGs, with the shipped card art and portraits.

    python Tools/tests/duel/render_frame.py DIR/*.json      # writes DIR/*.png; needs Pillow

Positions, colours and art are what the game draws. The font is a stand-in for the engine's Roboto.
"""

import json
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

TILE, TEXT, LINE = range(3)
FONTS = ("LiberationSans-Regular.ttf", "Arial.ttf", "arial.ttf", "DejaVuSans.ttf")


@lru_cache(maxsize=None)
def font(size: int):
    for name in FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


@lru_cache(maxsize=256)
def texture(path: str):
    return Image.open(path).convert("RGBA")


def srgb(rgba):
    """Unreal's canvas colours are linear."""
    def channel(v):
        v = min(max(v, 0.0), 1.0)
        return round(255 * (v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055))
    return (*map(channel, rgba[:3]), round(255 * min(max(rgba[3], 0.0), 1.0)))


def render(frame: dict) -> Image.Image:
    image = Image.new("RGBA", (int(frame["w"]), int(frame["h"])), (70, 110, 140, 255))
    for kind, x, y, w, h, r, g, b, a, label, size, u0, v0, u1, v1 in frame["items"]:
        color = srgb((r, g, b, a))
        if color[3] == 0:
            continue
        if kind == LINE:
            x0, y0, x1, y1 = min(x, w), min(y, h), max(x, w), max(y, h)
        else:
            x0, y0, x1, y1 = x, y, x + w, y + h
        pad = 4 + int(size)
        box = (max(0, int(x0) - pad), max(0, int(y0) - pad), min(image.width, int(x1) + pad), min(image.height, int(y1) + pad))
        if box[0] >= box[2] or box[1] >= box[3]:
            continue
        if kind == TILE and label:
            art = texture(label)
            crop = art.crop((int(u0 * art.width), int(v0 * art.height), max(int(u1 * art.width), 1), max(int(v1 * art.height), 1)))
            crop = crop.resize((max(1, round(w)), max(1, round(h))), Image.LANCZOS)
            tint = Image.new("RGBA", crop.size, color)
            crop = Image.composite(crop, Image.new("RGBA", crop.size), crop.getchannel("A"))
            bands = [Image.blend(c, Image.eval(c, lambda v, t=t: v * t // 255), 1.0) for c, t in zip(crop.split(), tint.getpixel((0, 0)))]
            image.alpha_composite(Image.merge("RGBA", bands), (max(0, round(x)), max(0, round(y))),
                                  (max(0, -round(x)), max(0, -round(y))))
            continue
        layer = Image.new("RGBA", (box[2] - box[0], box[3] - box[1]))
        draw = ImageDraw.Draw(layer)
        if kind == TILE:
            draw.rectangle((x - box[0], y - box[1], x + w - box[0] - 1, y + h - box[1] - 1), fill=color)
        elif kind == LINE:
            draw.line((x - box[0], y - box[1], w - box[0], h - box[1]), fill=color, width=max(1, round(size)))
        else:
            draw.text((x - box[0], y - box[1]), label, fill=color, font=font(max(1, round(size))))
        image.alpha_composite(layer, box[:2])
    return image.convert("RGB")


if __name__ == "__main__":
    for name in sys.argv[1:]:
        path = Path(name)
        render(json.loads(path.read_text(encoding="utf-8", errors="replace"))).save(path.with_suffix(".png"))
