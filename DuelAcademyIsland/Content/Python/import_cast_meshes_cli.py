"""Import the models of the cast again, onto the skeletons and materials that are already in the project.

    UnrealEditor-Cmd DuelAcademyIsland.uproject -ExecutePythonScript="<abs path>/import_cast_meshes_cli.py" -unattended -nosound
    ... -ExecutePythonScript="<abs path>/import_cast_meshes_cli.py SK_Anime_Alexis SK_Anime_Jaden"        (only these)

The meshes-only slice of the cast import in build_island_cli.py (about two minutes a character): no take, material or
level is touched. Fails when a character arrives without its face morphs or with a slot that has no material.
"""

import sys

import unreal

from duel_academy import common as C, importer as I


def main(names):
    info = C.load_json("cast.json")
    todo = [m for m in info["meshes"].values() if "file" in m and (not names or m["name"] in names)]
    unknown = sorted(set(names) - {m["name"] for m in todo})
    if unknown:
        raise RuntimeError(f"cast.json has no mesh {unknown}")
    failed = []
    subsystem = unreal.get_editor_subsystem(unreal.SkeletalMeshEditorSubsystem)
    I._set_fbx_interchange(False)
    try:
        for m in todo:
            base = C.load(f"{I.CHAR_DIR}/{info['groups'][m['group']]['skeleton_mesh']}")
            mesh = I._import_cast_mesh(m["file"], m["name"], base.get_editor_property("skeleton"))
            if mesh is None:
                failed.append(m["name"])
                continue
            slots = [str(s.get_editor_property("material_slot_name")) for s in mesh.get_editor_property("materials")]
            instances = {s: C.load(f"{C.MAT_DIR}/MI_{s}") for s in slots}
            instances = {s: i for s, i in instances.items() if i is not None}
            I._assign_slots(mesh, lambda s: s, instances, m["name"])
            face = I._lods(mesh)
            if not face or len(instances) < len(set(slots)):
                failed.append(m["name"])
            unreal.EditorAssetLibrary.save_loaded_asset(mesh)
            verts = [subsystem.get_num_verts(mesh, i) for i in range(subsystem.get_lod_count(mesh))]
            C.log(f"{m['name']}: {len(slots)} slots, {len(mesh.get_editor_property('morph_targets'))} morphs, vertices {verts}")
    finally:
        I._set_fbx_interchange(True)
    I._cleanup_abandoned_backups()
    if failed:
        raise RuntimeError(f"cast meshes with faults: {failed}")
    C.log(f"cast meshes: {len(todo)} imported and saved")


main(sys.argv[1:])
