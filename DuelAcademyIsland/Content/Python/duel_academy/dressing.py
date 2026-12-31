"""Merge the hand-dressed overlay (SourceAssets/Data/dressing.json) into the generated layout.

layout.json comes out of the Blender pipeline as a whole: one more picnic table there re-draws the random
numbers of the entire island's vegetation. The overlay carries everything placed on top of a finished layout
(Tools/dress_island.py writes it), in the layout's own schema and units, and is merged when the level is built.

No `import unreal` here: the generator, the reachability audit and the tests use the same merge as the editor.
It is strict on purpose. The level builder only warns about a missing mesh and turns an unknown bird into a
gull; an overlay that is wrong should stop the build with a name instead.
"""

import json
import math
import os

FILE = "dressing.json"

META_KEYS = {"version", "units", "generator"}
LIST_KEYS = ("floating", "lights", "emitters", "audio", "specials", "interacts", "npcs")
GROUP_KEYS = {"mesh", "label", "folder", "collision", "cull", "shadow", "items"}
GROUP_FLAGS = ("collision", "cull", "shadow")
EMITTER_KINDS = {"smoke", "steam", "mist", "sparks", "spray", "jet", "fireflies"}
BIRD_KINDS = {"gull", "songbird", "butterfly"}         # EDABirdKind (DALifeActors.h)
INTERACT_KINDS = {"sign", "info"}
WORLD_LIMIT = 153600.0                                 # half the world's edge in cm

REQUIRED = {
    "floating": ("mesh", "loc", "yaw"),
    "lights": ("loc", "color", "intensity", "radius"),
    "emitters": ("kind", "loc", "scale"),
    "audio": ("sound", "loc", "radius"),
    "specials": ("kind", "loc", "props"),
    "interacts": ("kind", "loc", "yaw", "title", "text"),
    # "points" may be empty (the person stands still) but not missing: without it level.py lets the NPC pick
    # random targets, and nobody has checked the ground there
    "npcs": ("loc", "yaw", "dorm", "cast", "name", "lines", "points"),
}


def load(data_dir):
    """The overlay as written by Tools/dress_island.py, or {} when there is none."""
    path = os.path.join(str(data_dir), FILE)
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as fp:
        return json.load(fp)


def _numbers(value, n, where):
    if not isinstance(value, (list, tuple)) or len(value) not in (n if isinstance(n, tuple) else (n,)):
        raise ValueError(f"dressing: {where} needs {n} numbers, got {value!r}")
    for v in value:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"dressing: {where} is not a finite number: {value!r}")


def _place(loc, where):
    _numbers(loc, 3, where)
    if max(abs(loc[0]), abs(loc[1])) > WORLD_LIMIT:
        raise ValueError(f"dressing: {where} lies outside the island: {loc!r}")


def _mesh(name, asset_names, where):
    # Fab paths are swapped in by level.py for the native names; written here they would be dropped as leftovers
    if not isinstance(name, str) or name.startswith("/"):
        raise ValueError(f"dressing: {where} must be a native mesh name, not {name!r}")
    if name not in asset_names:
        raise ValueError(f"dressing: {where} uses {name}, which is not in assets.json")


def _sound(item):
    """Whether an item is certainly in order. Asked first, because the ground cover alone is 45 000 of them; one that
    is not goes through the checks below, which say what is wrong."""
    return (len(item) in (5, 7) and {*map(type, item)} <= {int, float} and math.isfinite(sum(item)) and item[4] > 0
            and -WORLD_LIMIT <= item[0] <= WORLD_LIMIT and -WORLD_LIMIT <= item[1] <= WORLD_LIMIT)


def _group(key, group, base, asset_names):
    """The merged instance group: the layout's own items first (the Fab variants are dealt by index)."""
    unknown = set(group) - GROUP_KEYS
    if unknown:
        raise ValueError(f"dressing: instances.{key} has unknown keys {sorted(unknown)}")
    items = group.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError(f"dressing: instances.{key} has no items")
    for it in items:
        if type(it) is list and _sound(it):
            continue
        _numbers(it, (5, 7), f"instances.{key} item")
        if it[4] <= 0:
            raise ValueError(f"dressing: instances.{key} has an item of scale {it[4]}")
        _place(it[:3], f"instances.{key} item")
    if base is None:
        _mesh(group.get("mesh", key), asset_names, f"instances.{key}")
        missing = [k for k in ("folder",) + GROUP_FLAGS if k not in group]
        if missing:
            raise ValueError(f"dressing: new group instances.{key} needs {', '.join(missing)}")
        _numbers(group["cull"], 2, f"instances.{key}.cull")
        return dict(group, items=[list(it) for it in items])
    if group.get("mesh", base.get("mesh", key)) != base.get("mesh", key):
        raise ValueError(f"dressing: instances.{key} names another mesh than the layout's group")
    for k in GROUP_FLAGS:
        # one actor draws the whole group: a different flag would silently change every older instance
        if k in group and group[k] != base.get(k):
            raise ValueError(f"dressing: instances.{key}.{k} is {group[k]!r}, the layout has {base.get(k)!r}")
    # one shape per group, as layout.write keeps it: bare-yaw items get a level pitch / roll beside leaning ones
    lean = any(len(it) > 5 for it in base["items"][:1])
    return dict(base, items=base["items"] + [list(it) + [0.0, 0.0] if lean and len(it) == 5 else list(it)
                                             for it in items])


def _check_entry(kind, e, i, asset_names):
    where = f"{kind}[{i}]"
    if not isinstance(e, dict):
        raise ValueError(f"dressing: {where} is not an object")
    missing = [k for k in REQUIRED[kind] if k not in e]
    if missing:
        raise ValueError(f"dressing: {where} needs {', '.join(missing)}")
    _place(e["loc"], f"{where}.loc")
    if kind == "floating":
        _mesh(e["mesh"], asset_names, where)
    elif kind == "lights":
        _numbers(e["color"], 3, f"{where}.color")
    elif kind == "emitters" and e["kind"] not in EMITTER_KINDS:
        raise ValueError(f"dressing: {where} has the unknown emitter kind {e['kind']!r}")
    elif kind == "interacts" and e["kind"] not in INTERACT_KINDS:
        raise ValueError(f"dressing: {where} has the unknown interact kind {e['kind']!r}")
    elif kind == "specials":
        if e["kind"] != "birds" or e["props"].get("kind") not in BIRD_KINDS:
            raise ValueError(f"dressing: {where} is not a known flock: {e['kind']!r} {e['props'].get('kind')!r}")
    elif kind == "npcs":
        for p in e["points"]:
            _place(p, f"{where}.points")
        if not e["name"] or not e["lines"] or not all(isinstance(t, str) and t for t in e["lines"]):
            raise ValueError(f"dressing: {where} needs a name and lines")


def merge(layout, extra, asset_names):
    """layout with the overlay `extra` added; neither input is changed. ValueError names what does not fit."""
    if not extra:
        return layout
    unknown = set(extra) - META_KEYS - set(LIST_KEYS) - {"instances"}
    if unknown:
        raise ValueError(f"dressing: unknown keys {sorted(unknown)}")
    asset_names = set(asset_names)
    out = dict(layout)
    instances = dict(layout.get("instances", {}))
    for key, group in (extra.get("instances") or {}).items():
        instances[key] = _group(key, group, instances.get(key), asset_names)
    out["instances"] = instances
    for kind in LIST_KEYS:
        entries = extra.get(kind) or []
        for i, e in enumerate(entries):
            _check_entry(kind, e, i, asset_names)
        if entries:
            out[kind] = list(layout.get(kind, [])) + [dict(e) for e in entries]
    seen = {n.get("name") for n in layout.get("npcs", [])}
    for n in extra.get("npcs") or []:
        if n["name"] in seen:                          # actor labels and dialogue go by name
            raise ValueError(f"dressing: there already is an NPC called {n['name']!r}")
        seen.add(n["name"])
    return out
