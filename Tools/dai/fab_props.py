"""Swap the remaining procedural / simple GX props for local Fab meshes.

This is the companion to :mod:`dai.fab_nature`.  The vegetation swap covers the
trees, palms, bushes, ferns, flowers and grass.  This module covers the instance
groups where the stylized Fab packs are the better fit:

* rocks / cliffs / volcanic rock / pebbles -> StyleHex stones and Stylized PBR
  Nature rocks;
* the street lamp and the beach parasol -> College Raimon meshes.

The packs are licensed marketplace content and are **not committed**.  They are
installed locally by ``Tools/import_fab_nature.py``.  When they are absent the
native / third-party meshes stay in place, so a fresh checkout still builds.

The native names stay in ``layout.json``: placement, NPC clearance and the
footprint checker keep the procedural proportions they were tuned for.  The mesh
that is drawn is also the one that collides, so a Fab rock has to have about the
footprint of the native one.  Each instance is scaled from the native target
height to the Fab mesh's measured height.

Not swapped, on purpose: the College Raimon meshes once used for the bollard, the
trash bin, the beach chair and the vending machine are a stone lantern, a standing
ashtray, a folding steel chair and a table, and the Tropical palms once used for
the planter have no pot.  The native props are what their names say.

The donor palette is ``C:/dev/argh/ue5/Content/Data/fab_palette.json``.
"""

from __future__ import annotations

from . import fab_swap
from .fab_swap import Use

STYLEHEX_STONES = "/Game/StyleHex_Studio/Free_Packs/FREE_Stylized_Forest_Sample/Meshes/Stones"
PBR_ROCKS = "/Game/Stylized_PBR_Nature/Rocks/Assets"
COLLEGE = "/Game/CollegeRaimon/Meshes"

# (pitch, yaw, roll) that stands a College Raimon mesh up: they are authored with -Y up, and a roll of +90 turns
# Unreal's -Y upwards (-90 hangs them below the ground).
UPRIGHT = (0.0, 0.0, 90.0)


def _mesh(folder: str, name: str, height: float, width: float, depth: float, tris: int, category: str,
          ground: float = 0.0, nanite: bool = False, rot=None) -> tuple[str, dict]:
    """A row of ASSETS: metres at scale 1 and LOD 0 triangles, from Tools/measure_fab_nature.py, all of them
    after ``rot``.

    ``ground`` is the level, relative to the pivot, that goes on the native ground line, and ``height`` is
    measured from it.  A rock's pivot is somewhere inside it, so there it is the lowest point.
    """
    asset = dict(path=f"{folder}/{name}.{name}", height=height, width=width, depth=depth, ground=ground,
                 tris=tris, nanite=nanite, category=category)
    if rot:
        asset["rot"] = rot
    return name, asset


ASSETS = dict([
    # StyleHex stylized stones
    _mesh(STYLEHEX_STONES, "SM_Stone_1", 0.840, 1.116, 1.203, 338, "rock", ground=-0.363),
    _mesh(STYLEHEX_STONES, "SM_Stone_2", 0.817, 1.165, 1.404, 510, "rock", ground=-0.434),
    _mesh(STYLEHEX_STONES, "SM_Stone_3", 1.861, 2.375, 2.865, 582, "rock", ground=-0.891),
    _mesh(STYLEHEX_STONES, "SM_Stone_Boulder_1", 3.414, 4.132, 4.887, 1286, "rock", ground=-1.368),
    # Stylized PBR Nature rocks
    _mesh(PBR_ROCKS, "SM_R_Rock_01", 2.739, 3.781, 3.940, 374, "rock", ground=-1.244, nanite=True),
    _mesh(PBR_ROCKS, "SM_R_Rock_04", 3.065, 3.092, 2.776, 356, "rock", ground=-1.340, nanite=True),
    _mesh(PBR_ROCKS, "SM_R_Rock_05", 6.524, 3.921, 3.922, 422, "rock", ground=-1.813, nanite=True),
    _mesh(PBR_ROCKS, "SM_S_Rock_02", 6.317, 5.797, 6.301, 400, "rock", ground=-3.182, nanite=True),
    _mesh(PBR_ROCKS, "SM_S_Rock_03", 4.056, 3.169, 4.129, 418, "rock", ground=-2.382, nanite=True),
    _mesh(PBR_ROCKS, "SM_S_Rock_04", 9.912, 4.384, 4.458, 544, "rock", ground=-4.968, nanite=True),
    _mesh(PBR_ROCKS, "SM_S_Rock_05", 6.957, 5.156, 5.164, 472, "rock", ground=-2.926, nanite=True),
    _mesh(PBR_ROCKS, "SM_S_Rock_06", 4.700, 6.470, 7.723, 362, "rock", ground=-2.327, nanite=True),
    _mesh(PBR_ROCKS, "SM_S_Rock_08", 5.905, 3.892, 3.935, 500, "rock", ground=-3.022, nanite=True),
    _mesh(PBR_ROCKS, "SM_S_Rock_09", 5.930, 10.352, 7.729, 510, "rock", ground=-2.748, nanite=True),
    # College Raimon street furniture, authored with -Y up
    _mesh(COLLEGE, "SM_ao017_polelight_1_lv1", 5.002, 0.820, 0.818, 269, "prop", nanite=True, rot=UPRIGHT),
    _mesh(COLLEGE, "SM_ao130_nosdw_parasol_lv1", 2.903, 2.543, 2.543, 266, "prop", nanite=True, rot=UPRIGHT),
])

# Category defaults mirror the native scatter flags in Tools/dai/layout.py.  A
# group's own flags win; these are only for hand-written groups without any.
CATEGORIES = {
    "rock": dict(collision=True, cull=(0, 0), shadow=True, folder="Island/vegetation"),
    "prop": dict(collision=True, cull=(0, 0), shadow=True, folder="Island/props"),
}

# native asset -> target height (m, at native scale 1) + Fab variants.  ``sink`` is how far the native rock
# reaches below its pivot (m at scale 1): the layout beds that underside into the slope, so the Fab one has to
# end as deep.  ``look`` picks other colours for the same meshes (fab_materials.py).
REPLACE = {
    # rocks / cliffs --------------------------------------------------------
    "SM_Rock_A": dict(target=1.4, sink=0.11, category="rock", variants=(
        Use("SM_Stone_1", 2.0), Use("SM_Stone_2", 2.0), Use("SM_Stone_3"), Use("SM_R_Rock_04", 1.0, 1.1))),
    "SM_Rock_B": dict(target=1.05, sink=0.08, category="rock", variants=(
        Use("SM_Stone_1", 2.0), Use("SM_Stone_2", 2.0), Use("SM_Stone_3"))),
    # a tall slab, 3 m wide: only the slender rocks keep out of the way of what stands next to it
    "SM_Rock_C": dict(target=5.2, sink=0.39, category="rock", variants=(
        Use("SM_R_Rock_05", 2.0), Use("SM_S_Rock_04"), Use("SM_S_Rock_05"), Use("SM_S_Rock_08"))),
    "SM_Rock_D": dict(target=3.5, sink=0.37, category="rock", variants=(
        Use("SM_Stone_Boulder_1", 2.0), Use("SM_Stone_3"), Use("SM_R_Rock_01", 1.0, 0.9), Use("SM_S_Rock_03"))),
    "SM_CliffRock_A": dict(target=12.6, sink=0.95, category="rock", variants=(
        Use("SM_S_Rock_02", 2.0), Use("SM_S_Rock_05"), Use("SM_S_Rock_08"), Use("SM_S_Rock_09", 1.0, 0.7),
        Use("SM_S_Rock_06", 1.0, 0.7))),
    "SM_VolcanicRock_A": dict(target=3.6, sink=0.27, category="rock", look="volcanic", variants=(
        Use("SM_R_Rock_04", 2.0), Use("SM_R_Rock_01", 1.0, 0.9), Use("SM_S_Rock_03"),
        Use("SM_R_Rock_05", 1.0, 1.2))),
    "SM_Pebbles_A": dict(target=0.3, category="rock", variants=(
        Use("SM_Stone_1"), Use("SM_Stone_2"), Use("SM_Stone_3"))),
    # street furniture ------------------------------------------------------
    # 4.2 m puts the lamp's head around the light the layout hangs 3.8 m above the ground
    "SM_LampPost": dict(target=4.2, category="prop", variants=(Use("SM_ao017_polelight_1_lv1"),)),
    "SM_BeachUmbrella": dict(target=2.6, category="prop", variants=(Use("SM_ao130_nosdw_parasol_lv1"),)),
}


def installed(root: str | None = None) -> frozenset:
    """The names in ASSETS whose mesh is installed under ``root`` (this repository by default)."""
    return fab_swap.installed(ASSETS, root)


def is_replaced(asset: str) -> bool:
    """True when a native instance group is handled by this Fab layer."""
    return asset in REPLACE


def translate(groups: dict, have=None, banks=None) -> tuple[dict, dict]:
    """Native instance groups -> Fab instance groups (see fab_swap.translate)."""
    return fab_swap.translate(groups, ASSETS, REPLACE, CATEGORIES, have, banks)
