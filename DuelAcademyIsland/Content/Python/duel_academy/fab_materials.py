"""Material instances that make the local Fab packs look right on this island.

The packs' own files are never edited (they are licensed, not in git, and the importer may replace them).
Instead the level build puts instances in /Game/DuelAcademy/Materials/Fab and sets them on the scatter
components (dai.fab_nature / dai.fab_props say which meshes those are). Three kinds of trouble are solved here:

* StyleHex grass takes its colour from a runtime virtual texture of the ground, which this level does not
  have, so it came out black. Its own colour parameters are used instead, matched to T_Terrain_Grass_BC.
* The Stylized PBR rocks' master lacks the "used with instanced static meshes" flag; the editor sets it in
  memory only, so outside it instanced rocks fall back to the engine's default material. They get instances of
  this project's M_DA_PBR.
* The leaves of the palms are plain one-sided-lit cards that go dark from below, the pines are blue-black, the
  broadleaf trees teal, and LuxArt's plants glow in the dark. The leaf gradients of both packs are made for single, unscaled meshes (see _leaves and _lux). All of these are parameters or, for
  the palms, the PBR pack's own foliage master.

The tables are plain data and need no Unreal (Tools/tests/test_fab_materials.py). Colours are linear.
"""

FOLDER = "Fab"                                       # below common.MAT_DIR
PREFIX = "MI_Fab_"

# What the ground around the plants is painted with (mean linear colour of the terrain textures), the measure for
# the tints below. A lawn blade is lit from above like the lawn, so the two should agree.
LAWN = (0.194, 0.276, 0.045)
ROCK = (0.150, 0.132, 0.110)                         # between T_Terrain_Rock_BC and the native M_Rock
LAVA_ROCK = (0.045, 0.036, 0.034)                    # M_VolcanicRock with a little light in it

_FOREST = "/Game/StyleHex_Studio/Free_Packs/FREE_Stylized_Forest_Sample/Materials"
_PBR = "/Game/Stylized_PBR_Nature/Foliage/Materials"
_ROCKS = "/Game/Stylized_PBR_Nature/Rocks"
_TROPICAL = "/Game/TropicalGardenLounge/Vegetation"
_LUX = "/Game/Vegetation_Stylized_Pack_ByLuxArtStudios/Shaders/Material_Instances"
_FOLIAGE_MASTER = "/Game/Stylized_PBR_Nature/Foliage/Materials/M_Foliage_Master"
_DA_PBR = "/Game/DuelAcademy/Materials/M_DA_PBR"


def _spec(name, parent=None, vector=None, scalar=None, switch=None, texture=None):
    """parent: None = an instance of the pack's own material, which keeps everything not named here."""
    return dict(name=PREFIX + name, parent=parent, vector=vector or {}, scalar=scalar or {}, switch=switch or {},
                texture=texture or {})


def tint(target, mean):
    """The multiplier that brings a texture of this mean colour to the target colour. A channel the texture does not
    have (mean 0) stays 0 whatever it is multiplied by."""
    return tuple(round(t / m, 3) if m else 1.0 for t, m in zip(target, mean))


def _rock(name, textures, color, mean):
    base = f"{_ROCKS}/Textures/{textures}"
    return _spec(name, _DA_PBR, vector={"Tint": tint(color, mean), "RoughChannel": (0, 1, 0)},
                 scalar={"UseORM": 1.0, "MetalScale": 0.0},
                 texture={"BaseTex": base + "_D", "NormalTex": base + "_N", "ORMTex": base + "_ORM"})


def _lux(name, color=None):
    """LuxArt: no glow, and one colour instead of the gradient, which runs over a fixed number of centimetres above
    the ground and past its end colour, whatever the size of the plant."""
    if color is None:
        return _spec(name, scalar={"Emissive Intensity": 0.0})
    return _spec(name, vector={"Color Grass": color}, scalar={"Emissive Intensity": 0.0}, switch={"Use Gradient?": False})


def _leaves(name, color, subsurface):
    """StyleHex leaves in one colour. Their gradient goes from the bottom to the top of the component, and a scatter
    component is as high as the island: nearly every tree got the dark bottom colour."""
    return _spec(name, vector={"Color Base": color, "Subsurface Color": subsurface}, switch={"Use Gradient Color Blend?": False})


def _palm(name, texture, multiply):
    """Tropical leaves in the PBR pack's foliage master: two-sided foliage light, normals up, hardly any wind (the
    wind function moves the whole leaf, stem end included)."""
    return _spec(name, _FOLIAGE_MASTER,
                 vector={"Diffuse_Colour_Multiply": multiply, "Subsurface Colour": (0.16, 0.30, 0.05)},
                 scalar={"Subsurface Amount": 3.0, "Wind Intensity": 0.1, "Wind Weight": 0.05, "Spec": 0.3},
                 texture={"Diffuse": f"{_TROPICAL}/textures/{texture}"})


# mean linear colour of the pack textures that get tinted
_R_ROCKS, _S_ROCKS, _S_ROCKS_B = (0.157, 0.209, 0.205), (0.162, 0.214, 0.213), (0.163, 0.217, 0.214)
_STONE_SET, _STONE_BOULDER = (0.182, 0.206, 0.239), (0.159, 0.179, 0.208)
_LEAF_OLD, _CREAM_FLOWER = (0.185, 0.146, 0.097), (0.769, 0.637, 0.457)

# The PBR pack's leaves are painted one way and shown another: their textures carry brightness, curve, saturation and
# hue adjustments that Unreal applies when it builds them and that an exported picture does not have (pine: 5 x as
# bright). These are the means after them, as the shader samples them; with the raw ones the pines came out cream.
# (The grass is one flat colour, and its saturation adjustment takes all of the blue out: no tint brings that back.)
_GRASS_LEAF, _CLOVER_LEAF, _FERN_LEAF = (0.099, 0.202, 0.000), (0.063, 0.144, 0.012), (0.039, 0.121, 0.005)
_COMMON_LEAF, _PINE_LEAF = (0.096, 0.193, 0.020), (0.087, 0.184, 0.012)

# pack material -> the instance that replaces it on the island's scatter components
OVERRIDES = {
    # lawn and undergrowth
    f"{_FOREST}/Mat_Foliage/MI_Fol_Grass_Atlas": _spec(
        "Grass", vector={"Base Color": (0.160, 0.235, 0.038), "Top Color": (0.240, 0.335, 0.056)},
        switch={"Use RVT as Base Color?": False, "Use Blend Distance for Top Color?": False}),
    f"{_PBR}/MI_Grass": _spec("PBRGrass", vector={"Diffuse_Colour_Multiply": tint((0.200, 0.285, 0.046), _GRASS_LEAF)}),
    f"{_PBR}/MI_Clover": _spec("Clover", vector={"Diffuse_Colour_Multiply": tint((0.165, 0.290, 0.048), _CLOVER_LEAF)}),
    f"{_PBR}/MI_Fern": _spec("Fern", vector={"Diffuse_Colour_Multiply": tint((0.075, 0.170, 0.022), _FERN_LEAF)}),
    f"{_LUX}/MI_Grass_B": _lux("LuxGrass", (0.185, 0.265, 0.043)),
    f"{_LUX}/MI_Bush_Atlas": _lux("LuxAtlas"),
    # leaves
    f"{_FOREST}/Mat_Trees/MI_Tree_Leaves_Broadleaf": _leaves("Broadleaf", (0.095, 0.220, 0.032), (0.060, 0.100, 0.015)),
    f"{_FOREST}/Mat_Trees/MI_Tree_Leaves_Birch_A": _leaves("Birch", (0.125, 0.260, 0.035), (0.060, 0.100, 0.015)),
    f"{_FOREST}/Mat_Foliage/MI_Fol_Bushes": _leaves("Bushes", (0.085, 0.205, 0.030), (0.030, 0.060, 0.010)),
    f"{_PBR}/MI_Common_Tree_Leaves": _spec("CommonTree", vector={"Diffuse_Colour_Multiply": tint((0.150, 0.275, 0.038), _COMMON_LEAF)}),
    f"{_PBR}/MI_Pine_Tree_Leaves": _spec(
        "Pine", vector={"Diffuse_Colour_Multiply": tint((0.045, 0.105, 0.020), _PINE_LEAF),
                        "Subsurface Colour": (0.10, 0.20, 0.03)}, scalar={"Subsurface Amount": 1.5}),
    f"{_LUX}/MI_Bush_A": _lux("LuxLeafA", (0.100, 0.205, 0.028)),
    f"{_LUX}/MI_Bush_B": _lux("LuxLeafB", (0.150, 0.235, 0.040)),
    f"{_LUX}/MI_Bush_C": _lux("LuxLeafC", (0.135, 0.215, 0.026)),
    f"{_LUX}/MI_Bush_D": _lux("LuxLeafD", (0.080, 0.200, 0.024)),
    f"{_LUX}/MI_Tree_Leaf_A": _lux("LuxTreeA", (0.115, 0.265, 0.034)),
    f"{_LUX}/MI_Tree_Leaf_D": _lux("LuxTreeD", (0.420, 0.130, 0.018)),     # an autumn tree here and there
    f"{_LUX}/MI_Trunk": _lux("LuxTrunk"),
    # palms, beach grass
    f"{_TROPICAL}/Materials/M_Leaf_New": _palm("PalmNew", "T_Leaf_NEW", tint((0.150, 0.275, 0.040), (0.176, 0.166, 0.036))),
    f"{_TROPICAL}/Materials/M_Leaf_MID": _palm("PalmMid", "T_Leaf_NEW", tint((0.185, 0.270, 0.045), (0.176, 0.166, 0.036))),
    f"{_TROPICAL}/Materials/M_Leaf_OLD": _palm("PalmOld", "T_Leaf_OLD", tint((0.240, 0.185, 0.100), _LEAF_OLD)),
    # stones
    f"{_FOREST}/Mat_Stones/MI_Stone_Set": _spec("StoneSet", vector={"Color Tint": tint(ROCK, _STONE_SET)}, switch={"Use Color Tint?": True}),
    f"{_FOREST}/Mat_Stones/MI_Stone_Boulder": _spec("StoneBoulder", vector={"Color Tint": tint(ROCK, _STONE_BOULDER)}, switch={"Use Color Tint?": True}),
    f"{_ROCKS}/Materials/MI_R_Rock_1-5": _rock("RRock", "T_R_Rocks_1-5", ROCK, _R_ROCKS),
    f"{_ROCKS}/Materials/MI_S_Rock_1-6": _rock("SRock", "T_S_Rocks_1-6", ROCK, _S_ROCKS),
    f"{_ROCKS}/Materials/MI_S_Rock_7-11": _rock("SRockB", "T_S_Rocks_7-11", ROCK, _S_ROCKS_B),
}

# A group's "look" (REPLACE in fab_props and fab_nature) replaces some of them
LOOKS = {
    # more than half of a palm's leaves are "old" ones; the straw colour that suits dry beach grass made a brown crown
    "palm": {
        f"{_TROPICAL}/Materials/M_Leaf_OLD": _palm("PalmOld_Crown", "T_Leaf_OLD", tint((0.175, 0.230, 0.050), _LEAF_OLD)),
    },
    # the pack has no red flower: the cream one, dyed
    "red": {
        f"{_FOREST}/Mat_Foliage/MI_Fol_Flower_Atlas": _spec(
            "Flower_Red", vector={"Custom Color": tint((0.600, 0.040, 0.045), _CREAM_FLOWER)},
            switch={"Use Custom Color for Mask?": True, "Desaturate Texture?": False}),
    },
    "volcanic": {
        f"{_ROCKS}/Materials/MI_R_Rock_1-5": _rock("RRock_Volcanic", "T_R_Rocks_1-5", LAVA_ROCK, _R_ROCKS),
        f"{_ROCKS}/Materials/MI_S_Rock_1-6": _rock("SRock_Volcanic", "T_S_Rocks_1-6", LAVA_ROCK, _S_ROCKS),
    },
}


def override(material_path, look=""):
    """The spec for a pack material (package or object path), or None to leave it as the pack made it."""
    package = material_path.split(".", 1)[0]
    return LOOKS.get(look, {}).get(package) or OVERRIDES.get(package)


class Dresser:
    """Builds the instances the level needs, once each, and sets them on the scatter components."""

    def __init__(self):
        self.done = {}                               # instance name -> material instance, or None if it failed

    def dress(self, component, mesh, look=""):
        """Replace the pack materials of a scatter component; the number of slots changed."""
        n = 0
        for i, slot in enumerate(mesh.static_materials):
            source = slot.material_interface
            spec = override(source.get_path_name(), look) if source is not None else None
            mi = self.instance(spec, source) if spec else None
            if mi is not None:
                component.set_material(i, mi)
                n += 1
        return n

    def instance(self, spec, source):
        if spec["name"] not in self.done:
            from . import common as C
            try:
                self.done[spec["name"]] = self._build(spec, source)
            except Exception as e:  # noqa: BLE001 - the pack's own material is a poorer look, not a broken level
                C.warn(f"{spec['name']}: {e}; keeping {source.get_name()}")
                self.done[spec["name"]] = None
        return self.done[spec["name"]]

    @staticmethod
    def _build(spec, source):
        import unreal
        from . import common as C
        mel = unreal.MaterialEditingLibrary
        parent = C.load(spec["parent"]) if spec["parent"] else source
        textures = {k: C.load(path) for k, path in spec["texture"].items()}
        missing = [spec["texture"][k] for k, tex in textures.items() if tex is None]
        if parent is None:
            missing.append(spec["parent"])
        if missing:
            raise RuntimeError(f"not installed: {', '.join(missing)}")
        folder = f"{C.MAT_DIR}/{FOLDER}"
        C.ensure_dir(folder)
        mi = C.load(f"{folder}/{spec['name']}")
        if mi is None:
            mi = C.asset_tools().create_asset(spec["name"], folder, unreal.MaterialInstanceConstant,
                                             unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, parent)
        mel.clear_all_material_instance_parameters(mi)   # what an older table set and this one does not
        known = {"vector": set(map(str, mel.get_vector_parameter_names(parent))),
                 "scalar": set(map(str, mel.get_scalar_parameter_names(parent))),
                 "texture": set(map(str, mel.get_texture_parameter_names(parent))),
                 "switch": set(map(str, mel.get_static_switch_parameter_names(parent)))}
        for kind, names in known.items():
            unknown = set(spec[kind]) - names
            if unknown:                              # another version of the pack: do not guess
                raise RuntimeError(f"{parent.get_name()} has no {kind} parameter {', '.join(sorted(unknown))}")
        for name, on in spec["switch"].items():
            mel.set_material_instance_static_switch_parameter_value(mi, name, on)
        for name, value in spec["vector"].items():
            mel.set_material_instance_vector_parameter_value(mi, name, C.lc(value))
        for name, value in spec["scalar"].items():
            mel.set_material_instance_scalar_parameter_value(mi, name, value)
        for name, tex in textures.items():
            mel.set_material_instance_texture_parameter_value(mi, name, tex)
        mel.update_material_instance(mi)
        unreal.EditorAssetLibrary.save_loaded_asset(mi)
        return mi

    def prune(self):
        """Delete instances an earlier build made and this one did not use: the whole project folder is cooked, and
        they may point into a pack that is gone."""
        import unreal
        from . import common as C
        folder = f"{C.MAT_DIR}/{FOLDER}"
        if not unreal.EditorAssetLibrary.does_directory_exist(folder):
            return
        for path in unreal.EditorAssetLibrary.list_assets(folder, recursive=False, include_folder=False):
            name = str(path).rsplit(".", 1)[-1]
            if name.startswith(PREFIX) and self.done.get(name) is None:
                unreal.EditorAssetLibrary.delete_asset(str(path))
