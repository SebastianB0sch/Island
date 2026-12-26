"""Import named animation takes of the cast onto the skeletons that are already in the project.

    UnrealEditor-Cmd DuelAcademyIsland.uproject -ExecutePythonScript="<abs path>/import_takes_cli.py Sprint" -unattended -nop4 -nullrhi -nosound

The takes-only slice of build_island_cli.py, for a take exported with Tools/build_takes.py: no mesh, material or
level is touched. Without names it imports every take of cast.json that the project does not have yet.
"""

import sys

import unreal

from duel_academy import common as C, importer as I


def wanted(info, states):
    """[(group, skeleton mesh name, anim entry)] of the takes to import."""
    out = []
    for group, g in info["groups"].items():
        for state, a in g["anims"].items():
            if state in states or (not states and not C.exists(f"{I.CHAR_DIR}/{a['name']}")):
                out.append((group, g["skeleton_mesh"], a))
    return out


def import_take(skeleton, a):
    path = f"{I.CHAR_DIR}/{a['name']}"
    is_new = not C.exists(path)
    backup = I._backup_asset(path)                      # a failed import puts the previous take back
    try:
        I._interchange_animation(I._cast_anim_path(a["file"]), a["name"], skeleton)
        seq = C.load(path) if C.exists(path) else None
        if seq is None:
            raise RuntimeError("importer produced no sequence")
        actual = seq.get_play_length()
        if abs(actual - float(a["seconds"])) > 0.02:
            raise RuntimeError(f"length {actual:.3f} s, cast.json says {a['seconds']} s")
        if not unreal.EditorAssetLibrary.save_loaded_asset(seq):
            raise RuntimeError("could not be saved")
    except Exception:
        if is_new and C.exists(path):                   # (without a backup an older take is still the one there)
            unreal.EditorAssetLibrary.delete_asset(path)
        I._restore_asset(backup, path)
        raise
    I._drop_backup(backup)
    C.log(f"take {a['name']}: {actual:.3f} s, imported and saved")


def main(states):
    info = C.load_json("cast.json")
    known = {s for g in info["groups"].values() for s in g["anims"]}
    unknown = [s for s in states if s not in known]
    if unknown:
        raise RuntimeError(f"cast.json has no take {unknown}; it has {sorted(known)}")
    todo = wanted(info, states)
    failed = []
    try:
        for group, mesh_name, a in todo:
            mesh = C.load(f"{I.CHAR_DIR}/{mesh_name}")
            skeleton = mesh.get_editor_property("skeleton") if mesh else None
            if skeleton is None:
                failed.append(f"{a['name']}: {mesh_name} is not imported yet, run the full build once")
                continue
            try:
                import_take(skeleton, a)
            except Exception as exc:  # noqa: BLE001 - the other groups are still worth importing
                failed.append(f"{a['name']}: {exc}")
    finally:
        I._set_fbx_interchange(True)
    if failed:
        raise RuntimeError("takes not imported: " + "; ".join(failed))
    C.log(f"takes: {len(todo)} imported and saved")


main(sys.argv[1:])
