"""Swap the procedural GX vegetation for the local Fab nature packs.

The Fab packs are licensed marketplace content and are **not committed**.  They
are installed locally by ``Tools/import_fab_nature.py`` (the same pattern as the
optional Fab Anime Character Pack).  Whatever is not installed is left out of the
draw, and without any pack ``layout.json`` keeps the native vegetation, so a
fresh checkout still builds.

The native asset names stay in ``layout.json``: placement, NPC clearance and the
footprint checker all keep using the procedural proportions they were tuned for.
The Unreal level build imports this module and swaps the *render* meshes when the
local packs are installed, scaling each instance from the native target height to
the Fab mesh's own height.  Where the group collides, the Fab mesh's own collision
is what the player meets.

How the draw works is in :mod:`dai.fab_swap`; the colours these meshes wear in the
level are in ``DuelAcademyIsland/Content/Python/duel_academy/fab_materials.py``.

The donor palette is ``C:/dev/argh/ue5/Content/Data/fab_palette.json``.
"""

from __future__ import annotations

from . import fab_swap
from .fab_swap import Use

STYLEHEX = "/Game/StyleHex_Studio/Free_Packs/FREE_Stylized_Forest_Sample/Meshes"
PBR = "/Game/Stylized_PBR_Nature/Foliage/Assets"
TROPICAL = "/Game/TropicalGardenLounge/Vegetation/StaticMeshes"
LUXART = "/Game/Vegetation_Stylized_Pack_ByLuxArtStudios/Mesh"


def _mesh(folder: str, name: str, height: float, width: float, depth: float, tris: int, category: str,
          ground: float = 0.0, nanite: bool = False) -> tuple[str, dict]:
    """A row of ASSETS: metres at scale 1 and LOD 0 triangles, from Tools/measure_fab_nature.py.

    ``ground`` is the level, relative to the pivot, that goes on the terrain, and ``height`` is measured from
    it.  Plants keep it at the pivot: what the packs model below that is root, meant to be buried.
    """
    return name, dict(path=f"{folder}/{name}.{name}", height=height, width=width, depth=depth, ground=ground,
                      tris=tris, nanite=nanite, category=category)


ASSETS = dict([
    # StyleHex stylized forest
    _mesh(STYLEHEX + "/Trees", "SM_Tree_Birch_1", 12.070, 7.268, 7.695, 2712, "tree"),
    _mesh(STYLEHEX + "/Trees", "SM_Tree_Birch_2", 13.162, 8.738, 9.068, 2602, "tree"),
    _mesh(STYLEHEX + "/Trees", "SM_Tree_Broadleaf_1", 15.705, 9.396, 9.169, 2438, "tree"),
    _mesh(STYLEHEX + "/Trees", "SM_Tree_Broadleaf_2", 11.679, 8.371, 8.444, 1806, "tree"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Bush_1", 1.344, 2.111, 1.779, 256, "bush"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Bush_2", 2.405, 3.530, 3.045, 408, "bush"),
    # (only the petals are modelled, 17-20 cm above the pivot: the flowers of a taller plant)
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Flower_Clump_1", 0.321, 0.552, 0.545, 72, "flower"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Flower_Clump_2", 0.391, 0.595, 0.510, 80, "flower"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Flower_Clump_3", 0.309, 0.519, 0.577, 88, "flower"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Grass_Clump_1", 0.542, 0.941, 0.906, 65, "grass"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Grass_Clump_2", 0.487, 0.958, 0.995, 106, "grass"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Grass_Clump_3", 0.287, 0.701, 0.830, 99, "grass"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Grass_Clump_4", 0.700, 0.900, 1.061, 40, "grass"),
    _mesh(STYLEHEX + "/Foliage", "SM_Fol_Grass_Clump_5", 0.555, 0.407, 0.472, 112, "grass"),
    # Stylized PBR Nature
    _mesh(PBR, "SM_Common_Tree_01", 7.340, 9.607, 5.101, 1798, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_02", 6.613, 6.809, 6.015, 1524, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_03", 6.343, 6.446, 4.344, 1274, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_04", 6.860, 7.378, 9.005, 1404, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_05", 9.972, 7.111, 7.436, 923, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_06", 7.244, 7.137, 6.006, 1317, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_07", 6.970, 8.925, 6.520, 1729, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_08", 7.508, 7.720, 4.719, 1542, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_09", 7.588, 8.640, 5.886, 1117, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_10", 7.570, 9.436, 6.933, 1781, "tree", nanite=True),
    _mesh(PBR, "SM_Common_Tree_11", 8.068, 6.616, 5.997, 1906, "tree", nanite=True),
    _mesh(PBR, "SM_Pine_Tree_1", 8.623, 4.876, 5.418, 660, "tree", nanite=True),
    _mesh(PBR, "SM_Pine_Tree_2", 6.729, 3.154, 3.016, 560, "tree", nanite=True),
    _mesh(PBR, "SM_Pine_Tree_4", 1.626, 1.543, 1.609, 578, "bush", nanite=True),
    _mesh(PBR, "SM_Bush", 1.426, 1.521, 1.465, 64, "bush", nanite=True),
    _mesh(PBR, "SM_Fern", 0.294, 1.699, 1.775, 256, "fern", ground=0.032, nanite=True),
    _mesh(PBR, "SM_Grass", 0.608, 1.434, 1.456, 40, "grass", nanite=True),
    _mesh(PBR, "SM_Clover", 0.405, 1.135, 0.911, 72, "grass", nanite=True),
    # Tropical Garden Lounge
    _mesh(TROPICAL, "SM_PlamTree", 9.055, 6.248, 6.377, 3320, "tree", nanite=True),
    _mesh(TROPICAL, "SM_Cypress02", 4.361, 1.637, 1.580, 5134, "tree", nanite=True),
    _mesh(TROPICAL, "SM_PlamPlant01", 1.236, 0.599, 0.485, 4272, "bush", nanite=True),
    _mesh(TROPICAL, "SM_PlamPlant02", 1.727, 1.947, 1.389, 2345, "bush", nanite=True),
    _mesh(TROPICAL, "SM_MonsteraPlant", 0.417, 0.765, 0.691, 2777, "fern"),
    _mesh(TROPICAL, "SM_BeachGrass", 5.254, 8.161, 9.133, 986, "grass", nanite=True),
    _mesh(TROPICAL, "SM_GrassClumps_Straight", 8.604, 15.607, 17.038, 1529, "grass", nanite=True),
    _mesh(TROPICAL, "SM_Tulip01", 0.703, 0.486, 0.438, 1352, "flower", nanite=True),
    _mesh(TROPICAL, "SM_Tulip02", 0.657, 0.523, 0.491, 1174, "flower", nanite=True),
    _mesh(TROPICAL, "SM_Tulip03", 0.627, 0.453, 0.512, 1254, "flower", nanite=True),
    _mesh(TROPICAL, "SM_Tulip04", 0.610, 0.380, 0.353, 1353, "flower", nanite=True),
    # LuxArt stylized vegetation (S_Tree_C has no trunk collision and S_Flowers_A-D have 9.6k+ triangles: left out)
    _mesh(LUXART + "/Trees", "S_Tree_A", 7.342, 5.211, 5.044, 2200, "tree"),
    _mesh(LUXART + "/Trees", "S_Tree_B", 6.937, 5.471, 5.923, 3116, "tree"),
    _mesh(LUXART + "/Trees", "S_Tree_D", 4.973, 4.904, 3.615, 2850, "tree"),
    _mesh(LUXART + "/Trees", "S_Tree_E", 5.436, 4.073, 4.563, 2570, "tree"),
    _mesh(LUXART + "/Trees", "S_Tree_F", 4.967, 3.914, 3.648, 2656, "tree"),
    _mesh(LUXART + "/Trees", "S_Tree_G", 7.226, 6.485, 5.617, 3037, "tree"),
    _mesh(LUXART + "/Trees", "S_Tree_H", 8.258, 6.506, 5.802, 2212, "tree"),
    _mesh(LUXART + "/Trees", "S_Tree_I", 5.869, 4.320, 4.383, 2694, "tree"),
    _mesh(LUXART + "/Trees", "S_Tree_J", 12.231, 8.297, 7.013, 2812, "tree"),
    _mesh(LUXART + "/Bushes", "S_Bush_A", 0.998, 1.328, 1.334, 1656, "bush"),
    _mesh(LUXART + "/Bushes", "S_Bush_B", 0.852, 1.172, 1.160, 2064, "bush"),
    _mesh(LUXART + "/Bushes", "S_Bush_C", 1.102, 1.623, 1.556, 3684, "bush"),
    _mesh(LUXART + "/Bushes", "S_Bush_D", 1.120, 1.452, 1.426, 4170, "bush"),
    _mesh(LUXART + "/Bushes", "S_Fern_A", 0.405, 1.818, 1.682, 1596, "fern"),
    _mesh(LUXART + "/Bushes", "S_Fern_B", 1.006, 1.960, 1.959, 1235, "fern"),
    _mesh(LUXART + "/Bushes", "S_Fern_C", 0.565, 1.397, 1.324, 1596, "fern"),
    _mesh(LUXART + "/Bushes", "S_Fern_D", 0.494, 1.328, 1.252, 1045, "fern"),
    _mesh(LUXART + "/Bushes", "S_Flowers_E", 0.745, 0.694, 0.615, 1434, "flower"),
    _mesh(LUXART + "/Bushes", "S_Flowers_F", 0.686, 0.591, 0.532, 1392, "flower"),
    _mesh(LUXART + "/Bushes", "S_Flowers_G", 1.071, 0.405, 0.546, 438, "flower"),
    _mesh(LUXART + "/Bushes", "S_Grass_02A", 0.737, 1.324, 1.132, 170, "grass"),
    _mesh(LUXART + "/Bushes", "S_Cattail_A", 1.046, 0.507, 0.494, 834, "grass"),
    _mesh(LUXART + "/Bushes", "S_Cattail_B", 0.969, 0.296, 0.384, 320, "grass"),
])

# Category defaults mirror the native scatter flags in Tools/dai/layout.py.  A
# group's own flags win; these are only for hand-written groups without any.
_VEG = "Island/vegetation"
CATEGORIES = {
    "tree": dict(collision=True, cull=(0, 0), shadow=True, folder=_VEG),
    "bush": dict(collision=False, cull=(12000, 20000), shadow=True, folder=_VEG),
    "fern": dict(collision=False, cull=(4000, 8000), shadow=False, folder=_VEG),
    "flower": dict(collision=False, cull=(8000, 14000), shadow=True, folder=_VEG),
    "grass": dict(collision=False, cull=(3000, 6000), shadow=False, folder=_VEG),
}

# The flower clumps are loose petals; a low tuft in the same spot gives them their leaves.
_LEAVES = dict(under="SM_Fol_Grass_Clump_2", under_height=0.34)

# native asset -> target height (m, at native scale 1) + Fab variants.  LuxArt's plants have one LOD and no
# Nanite, so in the groups with thousands of instances they stay a minority.  ``look`` picks other colours for
# the same meshes (fab_materials.py): StyleHex has a golden, a cream and a violet flower but no red one.
REPLACE = {
    # trees -----------------------------------------------------------------
    "SM_PalmTree_A": dict(target=11.0, category="tree", look="palm", variants=(Use("SM_PlamTree"),)),
    "SM_PalmTree_B": dict(target=8.0, category="tree", look="palm", variants=(Use("SM_PlamTree"),)),
    "SM_BroadTree_A": dict(target=12.0, category="tree", variants=(
        Use("SM_Tree_Broadleaf_2", 2.5), Use("SM_Tree_Birch_2", 1.2), Use("SM_Common_Tree_05", 2.0),
        Use("SM_Common_Tree_11", 1.5, 0.9), Use("SM_Common_Tree_01", 0.8, 0.75), Use("SM_Common_Tree_02", 0.8, 0.75),
        Use("SM_Common_Tree_04", 0.8, 0.75), Use("SM_Common_Tree_06", 0.8, 0.8), Use("SM_Common_Tree_07", 0.8, 0.75),
        Use("SM_Common_Tree_08", 0.8, 0.8), Use("SM_Common_Tree_09", 0.8, 0.8), Use("SM_Common_Tree_10", 0.8, 0.75),
        Use("S_Tree_J", 1.5), Use("S_Tree_H", 0.8, 0.85), Use("S_Tree_G", 0.6, 0.75))),
    "SM_BroadTree_B": dict(target=16.0, category="tree", variants=(
        Use("SM_Tree_Broadleaf_1", 3.0), Use("SM_Tree_Broadleaf_2", 2.0, 0.9), Use("SM_Common_Tree_05", 1.5, 0.8),
        Use("S_Tree_J", 1.5, 0.9))),
    "SM_BroadTree_C": dict(target=6.0, category="tree", variants=(
        Use("SM_Tree_Birch_1", 1.5), Use("SM_Tree_Birch_2", 1.0), Use("SM_Common_Tree_03", 1.5),
        Use("S_Tree_A", 0.7), Use("S_Tree_B", 0.7), Use("S_Tree_D", 0.7, 0.9), Use("S_Tree_E", 0.7),
        Use("S_Tree_F", 0.7, 0.9), Use("S_Tree_I", 0.3))),
    "SM_PineTree_A": dict(target=14.0, category="tree", variants=(
        Use("SM_Pine_Tree_1", 1.0), Use("SM_Pine_Tree_2", 1.0, 0.85))),
    "SM_DeadTree_A": dict(target=9.0, category="tree", variants=(Use("SM_Cypress02"),)),
    # bushes ----------------------------------------------------------------
    "SM_Bush_A": dict(target=1.6, category="bush", variants=(
        Use("SM_Fol_Bush_1", 3.0), Use("SM_Fol_Bush_2", 2.0), Use("SM_Bush", 2.0),
        Use("S_Bush_A", 0.5, 0.8), Use("S_Bush_C", 0.2, 0.8), Use("S_Bush_D", 0.2, 0.8),
        Use("SM_Pine_Tree_4", 0.4, 1.1, "inland"), Use("SM_PlamPlant02", 2.5, 1.0, "coast"))),
    "SM_Bush_B": dict(target=1.0, category="bush", variants=(
        Use("SM_Fol_Bush_1", 3.0), Use("SM_Bush", 2.5), Use("S_Bush_B", 0.6), Use("S_Bush_A", 0.4),
        Use("SM_PlamPlant01", 1.2, 1.2, "coast"))),
    # flowers ---------------------------------------------------------------
    "SM_FlowerBush_Red": dict(target=0.45, category="flower", look="red", variants=(
        Use("SM_Fol_Flower_Clump_2", 2.5, **_LEAVES), Use("SM_Tulip02", 1.2, 1.4), Use("SM_Tulip04", 0.8, 1.3),
        Use("S_Flowers_G", 0.6, 1.8), Use("S_Bush_D", 0.4, 2.0))),
    "SM_FlowerBush_Yellow": dict(target=0.45, category="flower", variants=(
        Use("SM_Fol_Flower_Clump_1", 1.5, **_LEAVES), Use("SM_Tulip01", 0.8, 1.4), Use("SM_Tulip03", 0.8, 1.3),
        Use("S_Flowers_E", 1.0, 1.4), Use("S_Flowers_F", 1.0, 1.3), Use("S_Bush_C", 0.4, 2.0))),
    "SM_FlowerBush_Blue": dict(target=0.45, category="flower", variants=(
        Use("SM_Fol_Flower_Clump_3", **_LEAVES),)),
    "SM_FlowerBush_White": dict(target=0.45, category="flower", variants=(
        Use("SM_Fol_Flower_Clump_2", **_LEAVES),)),
    # undergrowth -----------------------------------------------------------
    "SM_Fern_A": dict(target=0.45, category="fern", variants=(
        Use("SM_Fern", 6.0, 0.8), Use("S_Fern_A", 0.5, 0.9), Use("S_Fern_B", 0.5, 1.3), Use("S_Fern_C", 0.5),
        Use("S_Fern_D", 0.5), Use("SM_MonsteraPlant", 0.3))),
    "SM_GrassClump_A": dict(target=0.6, category="grass", variants=(
        Use("SM_Fol_Grass_Clump_1", 2.0, 0.95), Use("SM_Fol_Grass_Clump_2", 2.0, 0.85),
        Use("SM_Fol_Grass_Clump_3", 1.5, 0.6), Use("SM_Fol_Grass_Clump_4", 2.0, 1.1),
        Use("SM_Fol_Grass_Clump_5", 1.5, 0.95), Use("SM_Grass", 2.0), Use("SM_Clover", 0.6, 0.5),
        Use("S_Grass_02A", 2.5), Use("SM_BeachGrass", 4.0, 1.5, "coast"),
        Use("SM_GrassClumps_Straight", 2.0, 1.4, "coast"), Use("S_Cattail_A", 4.0, 1.7, "bank"),
        Use("S_Cattail_B", 5.0, 1.55, "bank"))),
}


def installed(root: str | None = None) -> frozenset:
    """The names in ASSETS whose mesh is installed under ``root`` (this repository by default)."""
    return fab_swap.installed(ASSETS, root)


def is_replaced(asset: str) -> bool:
    """True when a native scatter/prop name is handled by the Fab layer."""
    return asset in REPLACE


def translate(groups: dict, have=None, banks=None) -> tuple[dict, dict]:
    """Native instance groups -> Fab instance groups (see fab_swap.translate)."""
    return fab_swap.translate(groups, ASSETS, REPLACE, CATEGORIES, have, banks)
