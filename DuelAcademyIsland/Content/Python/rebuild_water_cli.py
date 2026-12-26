"""Headless:  UnrealEditor-Cmd DuelAcademyIsland.uproject /Engine/Maps/Entry
               -ExecutePythonScript="<abs path>/rebuild_water_cli.py" -RenderOffscreen

Start it on the engine's empty map, as above: with the island open (the startup map) the graphics driver hung four
times out of four while the masters were being rebuilt; on the empty map it also takes one minute instead of ten.
Offscreen, because two of nine runs died presenting the editor window (887A002B), which can leave a master deleted.
Unreal can return exit code 0 even when this script failed: look for "water rebuild succeeded" in the log.

Imports the water textures and maps and rebuilds the water, river, pool, waterfall, fountain, terrain and road materials
with their instances from Data/materials.json and Data/water.json. Meshes, the level and every other material stay as
they are. This is the loop for tuning the look of the water: edit Tools/dai/palette.py, run Tools/refresh_water.py, run
this. Waits for the shaders and fails when one of them does not compile.

Not enough after a change of the wave sets themselves (OCEAN_WAVES / LAKE_WAVES): the level holds a copy of them for
everything that floats, which rebuild_level_cli.py renews."""

import os

import unreal

from duel_academy import common as C
from duel_academy import importer, materials


def rebuild_water():
    """True when every texture is there, every master compiled and every instance was written."""
    palette = C.load_json("materials.json")
    names = {os.path.basename(n) for n in importer.import_textures(only=importer.WATER_TEXTURES)}
    problems = [f"no source file for {n}" for n in sorted(importer.WATER_TEXTURES - names)]
    problems += [f"{n} did not import" for n in sorted(names) if materials.T(n) is None]
    materials.COMPILE_ERRORS.clear()
    materials.VERIFY_COMPILE = True
    try:
        masters, instances = materials.build_water_only(palette)
    finally:
        materials.VERIFY_COMPILE = False
    problems += [f"{name}: {line}" for name, lines in materials.COMPILE_ERRORS.items() for line in lines]
    problems += [f"master material {name} was not built" for name, _fn in materials.WATER_MASTERS if name not in masters]
    wanted = {name for name, spec in palette.items() if spec.get("kind") in materials.WATER_KINDS}
    problems += [f"instance MI_{name} was not built" for name in sorted(wanted - set(instances))]
    if not unreal.EditorAssetLibrary.save_directory(C.ROOT, only_if_is_dirty=True, recursive=True):
        problems.append(f"saving {C.ROOT} failed")
    for p in problems:
        unreal.log_error(f"[DuelAcademy] water: {p}")
    unreal.log(f"[DuelAcademy] water: {len(names)} textures, {len(masters)} masters, {len(instances)} instances")
    return not problems


if rebuild_water():
    unreal.log("[DuelAcademy] water rebuild succeeded")
else:
    unreal.log_error("[DuelAcademy] water rebuild FAILED")
    raise SystemExit(1)
