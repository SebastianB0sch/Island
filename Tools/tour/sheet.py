"""Contact sheet of tour pictures, optionally before / after in pairs.

    python Tools/tour/sheet.py out.jpg <folder> [names or prefixes ...] [--cols 3] [--width 640] [--against <folder>]
"""

import argparse
import os

from PIL import Image, ImageDraw


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("folder")
    ap.add_argument("names", nargs="*")
    ap.add_argument("--cols", type=int, default=3)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--against", default="", help="folder with the same shots from before: drawn left of each picture")
    ap.add_argument("--crop", default="", help="x0,y0,x1,y1 as fractions")
    a = ap.parse_args()
    files = sorted(f for f in os.listdir(a.folder) if f.endswith(".png"))
    if a.names:
        files = [f for n in a.names for f in files if f.startswith(n)]
    cells = []
    for f in files:
        if a.against:
            cells.append((os.path.join(a.against, f), "before " + f[:-4]))
        cells.append((os.path.join(a.folder, f), f[:-4]))
    pics = []
    for path, label in cells:
        im = Image.open(path).convert("RGB") if os.path.exists(path) else Image.new("RGB", (1600, 900))
        if a.crop:
            x0, y0, x1, y1 = (float(v) for v in a.crop.split(","))
            im = im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))
        im = im.resize((a.width, round(a.width * im.height / im.width)), Image.LANCZOS)
        ImageDraw.Draw(im).text((6, 4), label, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
        pics.append(im)
    h = max(p.height for p in pics)
    rows = (len(pics) + a.cols - 1) // a.cols
    sheet = Image.new("RGB", (a.cols * a.width, rows * h))
    for i, p in enumerate(pics):
        sheet.paste(p, (i % a.cols * a.width, i // a.cols * h))
    sheet.save(a.out, quality=88)
    print(a.out, sheet.size)


if __name__ == "__main__":
    main()
