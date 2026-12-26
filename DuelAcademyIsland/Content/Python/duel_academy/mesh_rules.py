"""Pure rules for imported static meshes: which palette material a slot gets, and how exact the Nanite
fallback mesh must be.

Standard library only, so the rules are unit-tested without Unreal (Tools/tests/test_mesh_rules.py);
``importer.py`` applies them.
"""

from __future__ import annotations

# The fallback is the mesh Unreal collides with ("complex as simple"), and draws whenever it cannot use
# Nanite. The engine default lets it deviate by 1 % of the mesh's size: over 2 m on the 270 m academy.
FALLBACK_TOLERANCE_M = 0.01
LARGE_MESH_M = 15.0


def palette_key(slot, materials):
    """Palette name of a slot, without importer suffixes ("M_Wood_001", "M_Wood.001", "M_Wood_Mat")."""
    slot = str(slot or "")
    if slot in materials:
        return slot
    base = slot.split(".")[0]
    for _ in range(3):
        if base in materials:
            return base
        head, sep, tail = base.rpartition("_")
        if not sep or not (tail.isdigit() or tail.lower() in ("mat", "material", "skinned")):
            break
        base = head
    return None


def slot_key(slot, imported, materials):
    """Palette name for a mesh's material slot.

    ``imported`` (imported_material_slot_name) is the name in the FBX that was read last. The slot's own
    name is only a label: a re-import over an existing asset keeps the old one, even when that slot now
    holds the faces of another material.
    """
    return palette_key(imported, materials) or palette_key(slot, materials)


def nanite_fallback(entry, size_m):
    """Fallback setting of a Nanite mesh: ("percent", share of the triangles, 0-1), ("error", percent of the
    mesh size), or None for the engine default."""
    if entry.get("collision", "complex") == "complex":
        return "percent", 1.0
    if size_m > LARGE_MESH_M and str(entry.get("folder", "")).startswith("Locations"):
        return "error", 100.0 * FALLBACK_TOLERANCE_M / size_m
    return None


def needs_exact_uvs(entry):
    """Whether the texture coordinates must be stored in 32 bits. Unreal rounds them to 16-bit floats: past 256 that is a
    step of a quarter, past 1024 of a whole metre. Roads, bridges and rivers are mapped in metres along their length and
    the summit of the volcano in metres of the island, so their textures would jump from vertex to vertex."""
    folder = entry.get("folder", "").split("/")
    return not entry.get("nanite") and (folder[0] in ("Roads", "Water") or folder[-1] == "volcano")


def mesh_problems(name, nanite, slots, fallback_tris, exact_tris):
    """Faults of an imported mesh, as text.

    ``slots``: (palette key, assigned material name, is translucent) per slot. ``exact_tris``: triangles the
    fallback must have because the mesh collides with it, or None when it may be simplified.
    """
    out = []
    for key, material, translucent in slots:
        if key and material != f"MI_{key}":
            out.append(f"{name}: slot {key} has material {material}")
        if nanite and translucent:
            out.append(f"{name}: translucent {material} on a Nanite mesh; Unreal draws its simplified fallback instead")
    if nanite and exact_tris and fallback_tris < 0.95 * exact_tris:
        out.append(f"{name}: collision mesh simplified to {fallback_tris} of {exact_tris} triangles")
    return out
