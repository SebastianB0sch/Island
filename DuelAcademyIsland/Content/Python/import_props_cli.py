"""Import catalog meshes that the project does not have yet, with their materials and collision.

    UnrealEditor-Cmd DuelAcademyIsland.uproject -ExecutePythonScript="<abs path>/import_props_cli.py" -unattended -nullrhi
    ... -ExecutePythonScript="<abs path>/import_props_cli.py SM_Campfire SM_NetRack"      (these, also when present)

The meshes-only slice of build_island_cli.py, for props exported with Tools/export_new_props.py. The materials must
have been built once; rebuild_level_cli.py places the props afterwards.
"""

import sys

import unreal

from duel_academy import common as C, importer as I, mesh_rules as MR


def unbuilt_materials(entry, mesh, palette, instances):
    """Faults of slots whose palette material has no MI_ asset yet: the mesh audit passes over them, and the mesh would
    show Unreal's grid material."""
    keys = {MR.slot_key(sm.get_editor_property("material_slot_name"),
                        sm.get_editor_property("imported_material_slot_name"), palette)
            for sm in mesh.get_editor_property("static_materials")}
    return [f"{entry['name']}: MI_{k} has not been built" for k in sorted(k for k in keys if k and k not in instances)]


def main(names):
    manifest = C.load_json("assets.json")
    known = {e["name"] for e in manifest}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise RuntimeError(f"assets.json has no mesh {unknown}")
    todo = [e for e in manifest
            if (e["name"] in names if names else not C.exists(f"{C.MESH_DIR}/{e['folder']}/{e['name']}"))]
    if not todo:
        C.log("meshes: nothing new to import")
        return
    palette = C.load_json("materials.json")
    instances = {n: C.load(f"{C.MAT_DIR}/MI_{n}") for n in palette}
    instances = {n: m for n, m in instances.items() if m is not None}
    meshes = I.import_meshes(todo)
    failed = [e["name"] for e in todo if e["name"] not in meshes]
    for e in todo:
        if e["name"] in meshes:
            I.configure_mesh(meshes[e["name"]], e, instances)
    problems = I.audit_meshes(todo, meshes, instances)
    for e in todo:
        if e["name"] in meshes:
            unbuilt = unbuilt_materials(e, meshes[e["name"]], palette, instances)
            for problem in unbuilt:
                C.error(f"mesh audit: {problem}")
            problems += unbuilt
    I.cleanup_imported_materials()
    if failed or problems:
        # nothing is saved: a faulty mesh on disk would count as imported in the next run without names
        raise RuntimeError(f"meshes not imported: {failed}; {len(problems)} audit problems; nothing was saved")
    failed = [e["name"] for e in todo if not unreal.EditorAssetLibrary.save_loaded_asset(meshes[e["name"]], False)]
    if failed:
        raise RuntimeError(f"meshes not saved: {failed}")
    C.log(f"meshes: {len(todo)} imported, configured and saved")


main(sys.argv[1:])
