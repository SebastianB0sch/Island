"""Measure the installed Fab nature / prop meshes (headless Unreal editor) and check the swap tables against them.

The swappers (Tools/dai/fab_nature.py and Tools/dai/fab_props.py) scale every Fab instance from the native target
height, so their ASSETS tables hold each mesh's height, footprint and ground level. This script measures every mesh
in them the way the level places it, i.e. after the entry's ``rot``, and writes:

    DuelAcademyIsland/Saved/fab_nature_bounds.json
    DuelAcademyIsland/Saved/fab_props_bounds.json

with height, bottom, width and depth in cm, the LOD 0 triangle count, the number of LODs, Nanite and the number of
simple collision shapes. A line "FABMEASURE DIFFERS" names each table value that is more than 1 cm (or one triangle)
off; the last line counts them. After adding a mesh to a table, run this and copy the numbers.

    UnrealEditor-Cmd DuelAcademyIsland.uproject -ExecutePythonScript=<repo>/Tools/measure_fab_nature.py ^
        -unattended -nosplash -nullrhi -NoSourceControl
"""

import json
import os
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "Tools"))

from dai import fab_nature, fab_props  # noqa: E402  (pure-Python modules, safe outside Blender)


def upright(box, rot):
    """The box's extent (min, max) in cm after the rotation; rot turns by right angles only."""
    turn = unreal.Rotator(pitch=rot[0], yaw=rot[1], roll=rot[2])
    corners = [unreal.MathLibrary.greater_greater_vector_rotator(unreal.Vector(x, y, z), turn)
               for x in (box.min.x, box.max.x) for y in (box.min.y, box.max.y) for z in (box.min.z, box.max.z)]
    axes = [[getattr(c, a) for c in corners] for a in "xyz"]
    return [min(a) for a in axes], [max(a) for a in axes]


def differences(spec, m):
    """The table values of one ASSETS entry that the measured mesh contradicts."""
    ground = spec["ground"] * 100.0
    out = [f"{key} is {spec[key] * 100.0:.1f} cm, measured {value:.1f}"
           for key, value in (("height", m["bottom_cm"] + m["height_cm"] - ground), ("width", m["width_cm"]),
                              ("depth", m["depth_cm"])) if abs(spec[key] * 100.0 - value) > 1.0]
    out += [f"{key} is {spec[key]}, measured {m[key]}" for key in ("tris", "nanite") if spec[key] != m[key]]
    if spec["category"] == "rock" and abs(ground - m["bottom_cm"]) > 1.0:
        out.append(f"ground is {ground:.1f} cm, the lowest point is {m['bottom_cm']:.1f}")
    return out


def measure(module, filename):
    out, wrong = {}, 0
    for name, spec in sorted(module.ASSETS.items()):
        mesh = unreal.EditorAssetLibrary.load_asset(spec["path"])
        if mesh is None:
            unreal.log_warning(f"FABMEASURE missing {spec['path']} (run Tools/import_fab_nature.py)")
            continue
        rot = spec.get("rot") or (0.0, 0.0, 0.0)
        low, high = upright(mesh.get_bounding_box(), rot)
        editor = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        m = dict(path=spec["path"], height_cm=high[2] - low[2], bottom_cm=low[2], width_cm=high[0] - low[0],
                 depth_cm=high[1] - low[1], rot=list(rot), tris=mesh.get_num_triangles(0), lods=mesh.get_num_lods(),
                 nanite=bool(editor.get_nanite_settings(mesh).enabled),
                 simple_collision=editor.get_simple_collision_count(mesh) + editor.get_convex_collision_count(mesh))
        out[name] = m
        for text in differences(spec, m):
            wrong += 1
            unreal.log_warning(f"FABMEASURE DIFFERS {name}: {text}")

    dest = os.path.join(REPO, "DuelAcademyIsland", "Saved", filename)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8") as fp:
        json.dump(out, fp, indent=1)
    unreal.log(f"FABMEASURE wrote {dest}: {len(out)} of {len(module.ASSETS)} meshes, {wrong} table values differ")


measure(fab_nature, "fab_nature_bounds.json")
measure(fab_props, "fab_props_bounds.json")
