"""Export named catalog props without running the layout stage.

    blender --background --factory-startup --python Tools/export_new_props.py -- SM_Campfire SM_NetRack ...
    blender --background --factory-startup --python Tools/export_new_props.py -- --missing
    ... --preview <dir>      also render a contact sheet of them beside a 1.72 m figure (no export with --dry-run)

The layout stage exports every prop, and re-draws the island's vegetation while it is at it. A new prop needs
neither: this writes only the named FBX files and their assets.json entries, in the form layout.export_props
gives them, and leaves every other mesh and every existing entry alone. A later layout run finds them in the
registry and carries on.
"""

import argparse
import importlib
import math
import os
import pkgutil
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOLS, ".blender_site"))
sys.path.insert(0, TOOLS)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from dai import assets, blend, config as C, jsonio  # noqa: E402
from dai.assets import props as P  # noqa: E402

HERO = 1.72


def load_palette():
    """Every asset module registers its materials on import; a prop may use any of them."""
    for m in pkgutil.iter_modules(assets.__path__):
        importlib.import_module(f"dai.assets.{m.name}")


def entry(name):
    nanite = any(t in name for t in ("Tree", "Palm", "Bush", "Rock", "Fern", "Grass", "Driftwood", "Stump", "Pebbles"))
    return dict(file=f"Meshes/Props/{name}.fbx", name=name, folder="Props", collision="simple", nanite=nanite, category="prop")


def export(names, manifest):
    out = os.path.join(C.OUT_MESHES, "Props")
    os.makedirs(out, exist_ok=True)
    known = {e["name"]: i for i, e in enumerate(manifest)}
    # behind the last prop, where a layout run would list them
    at = 1 + max((i for i, e in enumerate(manifest) if e.get("category") == "prop"), default=len(manifest) - 1)
    for name in names:
        obj = P.build_object(name, name)
        objs = [obj]
        for i, co in enumerate(P.collision_objects(name, obj)):
            co.name = f"UCX_{name}_{i:02d}"
            co.data.materials.clear()
            objs.append(co)
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        d = obj.dimensions
        try:
            blend.export_fbx(objs, os.path.join(out, name + ".fbx"), force=True)
        finally:
            blend.delete(objs)
        if name not in known:
            manifest.insert(at, entry(name))
            known[name] = at
            at += 1
        print(f"  {name}: {tris} tris, {d.x:.2f} x {d.y:.2f} x {d.z:.2f} m, {len(objs) - 1} hulls")


def preview(names, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    blend.reset_scene()
    from dai.geo import MeshBuilder
    cols, step = 5, 5.6
    rows = math.ceil(len(names) / cols)
    for i, name in enumerate(names):
        o = P.build_object(name, name)
        x, y = (i % cols) * step, -(i // cols) * step
        o.location = (x, y, 0)
        fig = MeshBuilder("figure")                           # a 1.72 m stand-in to judge the size by
        fig.cylinder((0, 0, 0), 0.13, HERO - 0.42, "M_AcademyRed", seg=10, radius_top=0.2)
        fig.sphere((0, 0, HERO - 0.18), 0.18, "M_CreamWall", seg=12, rings=8)
        f = fig.build(f"figure{i}")
        f.location = (x + 2.35, y + 0.7, 0)
    ground = MeshBuilder("ground")
    ground.box((step * (cols - 1) / 2, -step * (rows - 1) / 2, -0.06), (step * cols * 3, step * rows * 3, 0.1), "M_Concrete")
    ground.build("ground")
    blend.setup_world(sun_elev=42, sun_azim=200)
    blend.setup_render((1700, 420), 24)
    for r in range(rows):
        t = Vector((step * (cols - 1) / 2 + 0.3, -r * step, 0.85))
        cam = blend.camera(f"Cam{r}", t + Vector((0, -23.0, 9.0)), t, lens=29)
        blend.render(cam, os.path.join(out_dir, f"props_row{r}.png"))
    print(f"  preview -> {out_dir}: " + " | ".join(", ".join(names[r * cols:(r + 1) * cols]) for r in range(rows)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="*")
    ap.add_argument("--missing", action="store_true", help="every registered prop that has no assets.json entry yet")
    ap.add_argument("--preview", default=None, help="folder for a contact sheet")
    ap.add_argument("--dry-run", action="store_true", help="export nothing")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    path = os.path.join(C.OUT_DATA, "assets.json")
    manifest = jsonio.read_json(path)
    names = list(args.names)
    if args.missing:
        have = {e["name"] for e in manifest}
        names += [n for n in P.REGISTRY if n not in have and n not in names]
    unknown = [n for n in names if n not in P.REGISTRY]
    if unknown or not names:
        print(f"export_new_props: {'unknown props: ' + ', '.join(unknown) if unknown else 'nothing to do'}")
        return 2 if unknown else 0
    load_palette()
    materials = jsonio.read_json(os.path.join(C.OUT_DATA, "materials.json"))
    lacking = sorted({m for n in names if not P.is_thirdparty(n) for m in P.get(n)[0].face_mats} - set(materials))
    if lacking:
        print(f"export_new_props: materials the island does not have: {', '.join(lacking)}")
        return 1
    blend.reset_scene()
    if not args.dry_run:
        export(names, manifest)
        jsonio.write_json(path, manifest, indent=1)
    if args.preview:
        preview(names, args.preview)
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        raise SystemExit(code)
