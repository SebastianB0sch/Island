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


LEAFY = ("Tree", "Bush", "Grass", "Fern", "PottedPlant")


def keeps_area(entry):
    """Whether the leaves that are left from afar grow by what the others covered (Nanite's "Preserve Area"). Without it a
    crown made of thousands of loose leaves gets thinner with every simplification, until the sky shows through a wood.
    Epic: for all foliage, and for nothing else."""
    return bool(entry.get("nanite")) and any(k in entry.get("name", "") for k in LEAFY)


def needs_exact_uvs(entry):
    """Whether the texture coordinates must be stored in 32 bits. Unreal rounds them to 16-bit floats: past 256 that is a
    step of a quarter, past 1024 of a whole metre. Roads, bridges and rivers are mapped in metres along their length and
    the buildings and the summit of the volcano in metres of their place, so their textures would jump from vertex to vertex."""
    return not entry.get("nanite") and entry.get("folder", "").split("/")[0] in ("Roads", "Water", "Locations")


def light_detail(entry, top_m):
    """distance_field_resolution_scale of a mesh, or None for the engine's default. Lumen lights the world with a coarse copy
    of every mesh. A terrain tile is 384 m wide and its copy so rough that it stood above the sea bed in places: dark green
    stains in the shallows for the first half minute after loading. Twice as fine is enough (four times looks the same).
    Tiles that lie deep under the sea (top_m: their highest point) are left as they are; nobody sees their bed."""
    if str(entry.get("name", "")).startswith("SM_Terrain_") and top_m > -10.0:
        return 2.0
    return None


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
