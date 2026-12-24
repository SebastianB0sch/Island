"""Headless:  UnrealEditor-Cmd DuelAcademyIsland.uproject -ExecutePythonScript="<abs path>/reconfigure_meshes_cli.py"

Re-applies materials, collision and Nanite settings to the imported meshes (no import, level untouched)."""

import unreal

from duel_academy import build

if build.reconfigure_meshes():
    unreal.log("[DuelAcademy] reconfigure meshes succeeded")
else:
    unreal.log_error("[DuelAcademy] reconfigure meshes FAILED")
    raise SystemExit(1)
