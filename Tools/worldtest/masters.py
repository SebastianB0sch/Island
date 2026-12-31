"""What the material scripts really build: materials.py run against the strict stand-in of the material editor
(Tools/tests/water/fake_unreal.py), with the island's own palette and textures.

    made = masters.built()
    made["materials"]["M_River"]     # {"master", "two_sided", "see_through", "masked", "uv": [0, 1], "colours": False}
    made["warnings"], made["errors"], made["problems"]

The answer is kept in the test cache: it depends only on the scripts, their data and the names of the textures.
"""

from __future__ import annotations

import functools
import importlib
import json
import sys
from pathlib import Path

import engine
from kernel import cxx

FAKE = Path(cxx.__file__).resolve().parent / "water" / "fake_unreal.py"
SCRIPTS = engine.PROJECT / "Content" / "Python" / "duel_academy"
DATA = engine.ASSETS_DIR / "Data"
TEXTURES = engine.ASSETS_DIR / "Textures"
IMAGES = (".png", ".jpg", ".jpeg", ".tga")                     # (importer.import_textures)


@functools.lru_cache(maxsize=1)
def texture_files():
    """{the name a material asks for ("ThirdParty/LampPost/T_LampPost_0_BC"): file}."""
    return {p.relative_to(TEXTURES).with_suffix("").as_posix(): p for p in sorted(TEXTURES.rglob("*"))
            if p.suffix.lower() in IMAGES}


def _reads(instance, switched):
    """(UV channels, whether vertex colour counts) of what an instance shows. switched: the parent's texture parameters
    are behind a strength that is 0 until a texture is set (DetailStrength, UseORM ...), so an unset one needs no UVs."""
    parent, seen, channels, colours = instance.parent, set(), set(), False
    todo = [n for n, _ in parent.outputs.values()] + [e for e in parent.expressions if type(e).__name__.endswith("Output")]
    while todo:
        node = todo.pop()
        kind = type(node).__name__.replace("MaterialExpression", "")
        if node in seen or (switched and kind == "TextureSampleParameter2D"
                            and str(node.prop("parameter_name")) not in instance.textures):
            continue
        seen.add(node)
        colours |= kind == "VertexColor"
        if kind == "TextureCoordinate":
            channels.add(int(node.prop("coordinate_index")))
        elif kind.startswith("TextureSample") and "UVs" not in node.inputs:
            channels.add(int(node.prop("const_coordinate") or 0))
        todo += [n for n, _ in node.inputs.values()]
    return sorted(channels), colours


def run(palette):
    """materials.build_all(palette): (the stand-in of the editor, {master: Material}, {palette name: instance})."""
    from duel_academy_loader import scripts
    kept = sys.modules.pop("fake_unreal", None)
    sys.path.insert(0, str(FAKE.parent))
    try:
        u = importlib.import_module("fake_unreal")
    finally:
        sys.path.remove(str(FAKE.parent))
        sys.modules.pop("fake_unreal", None)
        if kept is not None:
            sys.modules["fake_unreal"] = kept
    u.reset(str(engine.PROJECT))
    with scripts(u):
        materials = importlib.import_module("duel_academy.materials")
        kind = importlib.import_module("duel_academy.importer").texture_kind
        for name in texture_files():
            folder, _, base = name.rpartition("/")
            u.register_texture(base, kind(base), "/Game/DuelAcademy/Textures" + (f"/{folder}" if folder else ""))
        _, masters, instances = materials.build_all(palette)
    return u, masters, instances


@functools.lru_cache(maxsize=1)
def graphs():
    """(stand-in, {palette name: instance}) of the island's palette, for evaluate(): not cached on disk, some ten seconds."""
    u, _, instances = run(json.loads((DATA / "materials.json").read_text(encoding="utf-8")))
    return u, instances


def build(palette):
    """run(palette), in the form built() describes."""
    u, masters, instances = run(palette)
    switched = {i.parent.name for i in instances.values() if i.textures}
    out = {}
    for name, i in instances.items():
        p = i.parent.props
        uv, colours = _reads(i, i.parent.name in switched)
        out[name] = {"master": i.parent.name, "two_sided": bool(p.get("two_sided")),
                     "masked": p["blend_mode"] == u.BlendMode.BLEND_MASKED,
                     "see_through": p["blend_mode"] in (u.BlendMode.BLEND_TRANSLUCENT, u.BlendMode.BLEND_ADDITIVE)
                     or p["shading_model"] == u.MaterialShadingModel.MSM_SINGLE_LAYER_WATER, "uv": uv, "colours": colours}
    return {"materials": out, "masters": sorted(masters), "warnings": list(u.LOG["warning"]), "errors": list(u.LOG["error"]),
            "problems": list(u.PROBLEMS)}


@functools.lru_cache(maxsize=1)
def built():
    """build() of the island's palette."""
    palette, store = DATA / "materials.json", cxx.cache_dir("masters")
    if store is None:
        return build(json.loads(palette.read_text(encoding="utf-8")))
    key = cxx.digest(Path(__file__), FAKE, *[DATA / f for f in ("materials.json", "water.json", "terrain_layers.json", "layout.json")], *sorted(SCRIPTS.glob("*.py")), *texture_files())
    path = store / f"{key[:32]}.json"
    if not path.exists():
        made = build(json.loads(palette.read_text(encoding="utf-8")))
        cxx.publish(path, lambda tmp: Path(tmp).write_text(json.dumps(made), encoding="utf-8"))
        for old in sorted(store.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[8:]:
            old.unlink(missing_ok=True)
    return json.loads(path.read_text(encoding="utf-8"))
