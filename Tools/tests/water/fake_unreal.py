"""A stand-in for the Unreal Editor's ``unreal`` Python module, just big enough to build the water materials
of DuelAcademyIsland/Content/Python/duel_academy/materials.py outside the engine.

It is deliberately strict where the real editor is silent or only fails at shader-compile time:

* only the material expression classes listed in EXPRESSIONS exist (anything else is an AttributeError, as in
  the editor), each with the input pins, output pins and editable properties the real class has;
* connecting to a pin that does not exist returns False (as MaterialEditingLibrary does);
* setting a parameter on a material instance that its parent does not declare is recorded in PROBLEMS;
* a texture sample without a texture, or with a sampler type that does not match the texture, is a PROBLEM
  (in the editor: a material that fails to compile and renders as the grey default material).

It can also *evaluate* a recorded graph numerically (evaluate()), which is how the tests prove that the node
graph of M_DA_Water computes the contract's Gerstner formulas.

Everything here is test scaffolding; nothing is imported by the game or the editor scripts.
"""

import math
import re

# --------------------------------------------------------------------------- log + asset registry
LOG = {"log": [], "warning": [], "error": []}
PROBLEMS = []          # things the real editor would only show as a broken material
ASSETS = {}            # object path -> fake asset
DIRECTORIES = set()
PROJECT_DIR = "."      # set by the test: the folder that holds SourceAssets/Data


def reset(project_dir="."):
    global PROJECT_DIR
    for entries in LOG.values():
        entries.clear()
    PROBLEMS.clear()
    ASSETS.clear()
    DIRECTORIES.clear()
    PROJECT_DIR = project_dir


def log(message):
    LOG["log"].append(str(message))


def log_warning(message):
    LOG["warning"].append(str(message))


def log_error(message):
    LOG["error"].append(str(message))


class Paths:
    @staticmethod
    def project_dir():
        return PROJECT_DIR

    @staticmethod
    def convert_relative_path_to_full(path):
        return path


# --------------------------------------------------------------------------- value types
class LinearColor:
    def __init__(self, r=0.0, g=0.0, b=0.0, a=1.0):
        self.r, self.g, self.b, self.a = float(r), float(g), float(b), float(a)

    def rgba(self):
        return (self.r, self.g, self.b, self.a)


class Vector:
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)


class Vector2D:
    def __init__(self, x=0.0, y=0.0):
        self.x, self.y = float(x), float(y)


def _enum(name, *members):
    return type(name, (), {m: f"{name}.{m}" for m in members})


MaterialSamplerType = _enum("MaterialSamplerType", "SAMPLERTYPE_COLOR", "SAMPLERTYPE_LINEAR_COLOR",
                            "SAMPLERTYPE_NORMAL", "SAMPLERTYPE_MASKS")
SamplerSourceMode = _enum("SamplerSourceMode", "SSM_FROM_TEXTURE_ASSET", "SSM_WRAP_WORLD_GROUP_SETTINGS",
                          "SSM_CLAMP_WORLD_GROUP_SETTINGS")
MaterialShadingModel = _enum("MaterialShadingModel", "MSM_UNLIT", "MSM_DEFAULT_LIT", "MSM_SINGLE_LAYER_WATER",
                             "MSM_TWO_SIDED_FOLIAGE")
BlendMode = _enum("BlendMode", "BLEND_OPAQUE", "BLEND_MASKED", "BLEND_TRANSLUCENT", "BLEND_ADDITIVE")
MaterialVectorCoordTransformSource = _enum("MaterialVectorCoordTransformSource", "TRANSFORMSOURCE_TANGENT",
                                           "TRANSFORMSOURCE_WORLD")
MaterialVectorCoordTransform = _enum("MaterialVectorCoordTransform", "TRANSFORM_TANGENT", "TRANSFORM_WORLD")
TranslucencyLightingMode = _enum("TranslucencyLightingMode", "TLM_VOLUMETRIC_NON_DIRECTIONAL",
                                 "TLM_SURFACE_PER_PIXEL_LIGHTING")
CustomMaterialOutputType = _enum("CustomMaterialOutputType", "CMOT_FLOAT1", "CMOT_FLOAT2", "CMOT_FLOAT3", "CMOT_FLOAT4")
TextureMipValueMode = _enum("TextureMipValueMode", "TMVM_NONE", "TMVM_MIP_LEVEL", "TMVM_MIP_BIAS")
MaterialProperty = _enum("MaterialProperty", "MP_BASE_COLOR", "MP_METALLIC", "MP_SPECULAR", "MP_ROUGHNESS",
                         "MP_EMISSIVE_COLOR", "MP_OPACITY", "MP_OPACITY_MASK", "MP_NORMAL",
                         "MP_WORLD_POSITION_OFFSET", "MP_AMBIENT_OCCLUSION", "MP_REFRACTION", "MP_SUBSURFACE_COLOR")

RefractionMode = _enum("RefractionMode", "RM_NONE", "RM_INDEX_OF_REFRACTION", "RM_PIXEL_NORMAL_OFFSET")
MaterialDomain = _enum("MaterialDomain", "MD_SURFACE", "MD_POST_PROCESS", "MD_DEFERRED_DECAL")
MaterialDecalResponse = _enum("MaterialDecalResponse", "MDR_COLOR_NORMAL_ROUGHNESS", "MDR_NONE")
BlendableLocation = _enum("BlendableLocation", "BL_SCENE_COLOR_BEFORE_DOF", "BL_SCENE_COLOR_AFTER_TONEMAPPING")
SceneTextureId = _enum("SceneTextureId", "PPI_POST_PROCESS_INPUT0", "PPI_DIFFUSE_COLOR", "PPI_ROUGHNESS",
                       "PPI_CUSTOM_STENCIL", "PPI_SCENE_DEPTH", "PPI_CUSTOM_DEPTH")

# sampler type each kind of fake texture needs (importer.texture_kind -> compression / sRGB -> sampler)
SAMPLER_FOR_KIND = {"color": MaterialSamplerType.SAMPLERTYPE_COLOR, "linear": MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR,
                    "normal": MaterialSamplerType.SAMPLERTYPE_NORMAL, "masks": MaterialSamplerType.SAMPLERTYPE_MASKS}


class Texture2D:
    def __init__(self, name, kind):
        self.name, self.kind = name, kind

    def get_name(self):
        return self.name


def register_texture(name, kind, folder="/Game/DuelAcademy/Textures"):
    tex = Texture2D(name, kind)
    ASSETS[f"{folder}/{name}"] = tex
    return tex


# --------------------------------------------------------------------------- material expressions
# class -> (input pins in order, output pins in order, editable properties). Pin and property names are the
# real ones of UE 5 (MaterialEditingLibrary matches pins by these names; "" = the first pin).
_TEX_OUT = ("RGB", "R", "G", "B", "A", "RGBA")
_TEX_PROPS = ("texture", "sampler_type", "sampler_source", "mip_value_mode", "const_mip_value", "const_coordinate")
EXPRESSIONS = {
    "MaterialExpressionWorldPosition": ((), ("XYZ",), ("world_position_shader_offset",)),
    "MaterialExpressionVertexNormalWS": ((), ("",), ()),
    "MaterialExpressionPixelNormalWS": ((), ("",), ()),
    "MaterialExpressionVertexColor": ((), ("", "R", "G", "B", "A"), ()),
    "MaterialExpressionTime": ((), ("",), ("ignore_pause", "override_period", "period")),
    "MaterialExpressionPixelDepth": ((), ("",), ()),
    "MaterialExpressionSceneDepthWithoutWater": (("UVs",), ("",), ("fallback_depth", "input_mode", "const_input")),
    "MaterialExpressionCameraVectorWS": ((), ("",), ()),
    "MaterialExpressionCameraPositionWS": ((), ("",), ()),
    "MaterialExpressionEyeAdaptation": ((), ("",), ()),
    "MaterialExpressionSceneTexture": (("UVs",), ("Color", "Size", "InvSize"), ("scene_texture_id", "filtered")),
    "MaterialExpressionTextureCoordinate": ((), ("",), ("coordinate_index", "u_tiling", "v_tiling")),
    "MaterialExpressionConstant": ((), ("",), ("r",)),
    "MaterialExpressionConstant3Vector": ((), ("",), ("constant",)),
    "MaterialExpressionScalarParameter": ((), ("",), ("parameter_name", "default_value", "group")),
    "MaterialExpressionVectorParameter": ((), ("", "R", "G", "B", "A"), ("parameter_name", "default_value", "group")),
    "MaterialExpressionCollectionParameter": ((), ("",), ("collection", "parameter_name")),
    "MaterialExpressionPerInstanceCustomData": (("DefaultValue",), ("",), ("data_index", "const_default_value")),
    "MaterialExpressionTextureSample": (("UVs", "Tex", "Apply View MipBias"), _TEX_OUT, _TEX_PROPS),
    "MaterialExpressionTextureSampleParameter2D": (("UVs", "Apply View MipBias"), _TEX_OUT,
                                                   _TEX_PROPS + ("parameter_name", "group")),
    "MaterialExpressionTextureObject": ((), ("",), ("texture", "sampler_type")),
    "MaterialExpressionTextureObjectParameter": ((), ("",), ("texture", "sampler_type", "parameter_name", "group")),
    "MaterialExpressionDDX": (("Value",), ("",), ()),
    "MaterialExpressionDDY": (("Value",), ("",), ()),
    "MaterialExpressionCustom": ((), ("return",), ("code", "output_type", "description", "inputs", "additional_outputs")),
    "MaterialExpressionPanner": (("Coordinate", "Time", "Speed"), ("",), ("speed_x", "speed_y", "const_coordinate")),
    "MaterialExpressionComponentMask": (("Input",), ("",), ("r", "g", "b", "a")),
    "MaterialExpressionAppendVector": (("A", "B"), ("",), ()),
    "MaterialExpressionMultiply": (("A", "B"), ("",), ("const_a", "const_b")),
    "MaterialExpressionAdd": (("A", "B"), ("",), ("const_a", "const_b")),
    "MaterialExpressionSubtract": (("A", "B"), ("",), ("const_a", "const_b")),
    "MaterialExpressionDivide": (("A", "B"), ("",), ("const_a", "const_b")),
    "MaterialExpressionMax": (("A", "B"), ("",), ("const_a", "const_b")),
    "MaterialExpressionMin": (("A", "B"), ("",), ("const_a", "const_b")),
    "MaterialExpressionDotProduct": (("A", "B"), ("",), ()),
    "MaterialExpressionCrossProduct": (("A", "B"), ("",), ()),
    "MaterialExpressionLinearInterpolate": (("A", "B", "Alpha"), ("",), ("const_a", "const_b", "const_alpha")),
    "MaterialExpressionSine": (("Input",), ("",), ("period",)),
    "MaterialExpressionCosine": (("Input",), ("",), ("period",)),
    "MaterialExpressionSaturate": (("Input",), ("",), ()),
    "MaterialExpressionSquareRoot": (("Input",), ("",), ()),
    "MaterialExpressionOneMinus": (("Input",), ("",), ()),
    "MaterialExpressionAbs": (("Input",), ("",), ()),
    "MaterialExpressionFrac": (("Input",), ("",), ()),
    "MaterialExpressionNormalize": (("VectorInput",), ("",), ()),
    "MaterialExpressionTransform": (("Input",), ("",), ("transform_source_type", "transform_type")),
    "MaterialExpressionFresnel": (("ExponentIn", "BaseReflectFractionIn", "Normal"), ("",),
                                  ("exponent", "base_reflect_fraction")),
    "MaterialExpressionDepthFade": (("Opacity", "FadeDistance"), ("",), ("opacity_default", "fade_distance_default")),
    "MaterialExpressionObjectPositionWS": ((), ("",), ()),
    "MaterialExpressionDeltaTime": ((), ("",), ()),
    "MaterialExpressionPerInstanceRandom": ((), ("",), ()),
    "MaterialExpressionVertexInterpolator": (("VS",), ("PS",), ()),
    "MaterialExpressionMotionVectorWorldOffsetOutput": (("Input",), (), ()),
    "MaterialExpressionTemporalResponsivenessOutput": (("Input",), (), ()),
    "MaterialExpressionSingleLayerWaterMaterialOutput": (
        ("Scattering Coefficients", "Absorption Coefficients", "Phase G", "Color Scale Behind Water"), (), ()),
}
# every input of these must be wired (their unconnected defaults are never what the water graphs want)
ALL_INPUTS_REQUIRED = {
    "MaterialExpressionComponentMask", "MaterialExpressionAppendVector", "MaterialExpressionMultiply",
    "MaterialExpressionAdd", "MaterialExpressionSubtract", "MaterialExpressionDivide", "MaterialExpressionMax",
    "MaterialExpressionMin", "MaterialExpressionDotProduct", "MaterialExpressionCrossProduct",
    "MaterialExpressionLinearInterpolate",
    "MaterialExpressionSine", "MaterialExpressionCosine", "MaterialExpressionSaturate", "MaterialExpressionOneMinus",
    "MaterialExpressionAbs", "MaterialExpressionFrac", "MaterialExpressionNormalize", "MaterialExpressionSquareRoot",
    "MaterialExpressionDDX", "MaterialExpressionDDY", "MaterialExpressionCustom",
}
_PROP_DEFAULTS = {"period": 1.0, "coordinate_index": 0, "speed_x": 0.0, "speed_y": 0.0, "r": 0.0}


class _Wiring(dict):
    """Properties or inputs of a node. A change of either makes what was worked out from the material's graph void."""

    def __init__(self, material):
        super().__init__()
        self.material = material


def _voids(name):
    change = getattr(dict, name)

    def changed(self, *args, **kwargs):
        self.material.changes += 1
        return change(self, *args, **kwargs)
    return changed


for _name in ("__setitem__", "__delitem__", "__ior__", "clear", "pop", "popitem", "setdefault", "update"):
    setattr(_Wiring, _name, _voids(_name))


class MaterialExpression:
    INPUTS = ()
    OUTPUTS = ()
    PROPS = ()

    def __init__(self, material):
        self.material = material
        self.props = _Wiring(material)
        self.inputs = _Wiring(material)       # pin name -> (node, output name)

    def set_editor_property(self, name, value):
        if name not in self.PROPS:
            raise AttributeError(f"{type(self).__name__}: no editable property '{name}'")
        self.props[name] = value
        if name == "inputs":                 # (a Custom node's pins are what it is told)
            self.INPUTS = tuple(str(i.get_editor_property("input_name")) for i in value)
        elif name == "additional_outputs":
            self.OUTPUTS = ("return", *(str(o.get_editor_property("output_name")) for o in value))

    def get_editor_property(self, name):
        if name not in self.PROPS:
            raise AttributeError(f"{type(self).__name__}: no editable property '{name}'")
        return self.props.get(name, _PROP_DEFAULTS.get(name))

    def prop(self, name):
        return self.props.get(name, _PROP_DEFAULTS.get(name))


for _name, (_ins, _outs, _props) in EXPRESSIONS.items():
    globals()[_name] = type(_name, (MaterialExpression,), {"INPUTS": _ins, "OUTPUTS": _outs, "PROPS": _props})


# --------------------------------------------------------------------------- assets
MATERIAL_PROPS = {"material_decal_response", "shading_model", "enable_responsive_aa", "blend_mode", "two_sided", "tangent_space_normal", "translucency_lighting_mode",
                  "used_with_instanced_static_meshes", "used_with_nanite", "used_with_skeletal_mesh",
                  "used_with_morph_targets", "material_domain", "blendable_location", "opacity_mask_clip_value",
                  "refraction_method", "has_pixel_animation", "max_world_position_offset_displacement"}


class Material:
    def __init__(self, name):
        self.name = name
        self.expressions = []
        self.changes = 0       # of the graph, to tell whether it is still the one it was
        self._derived, self._derived_at = {}, 0
        self.outputs = {}      # MaterialProperty -> (node, output name)
        self.props = {"tangent_space_normal": True, "blend_mode": BlendMode.BLEND_OPAQUE,
                      "shading_model": MaterialShadingModel.MSM_DEFAULT_LIT}

    def get_name(self):
        return self.name

    def set_editor_property(self, name, value):
        if name not in MATERIAL_PROPS:
            raise AttributeError(f"Material: no editable property '{name}'")
        if name == "shading_model" and value == MaterialShadingModel.MSM_SINGLE_LAYER_WATER and not any(
                type(e).__name__.endswith("SingleLayerWaterMaterialOutput") and e.inputs for e in self.expressions):
            # the editor compiles after every change from here on, and each time without the node is an error in its log
            PROBLEMS.append(f"{self.name}: single layer water before its output node is there and wired")
        self.props[name] = value

    def get_editor_property(self, name):
        return self.props.get(name)

    def derived(self, key, work):
        """work(), kept until the graph changes."""
        if self._derived_at != self.changes:
            self._derived, self._derived_at = {}, self.changes
        if key not in self._derived:
            self._derived[key] = work()
        return self._derived[key]

    def parameters(self, cls):
        """name -> node (an instance asks for every value it sets)."""
        return self.derived(cls, lambda: {str(e.prop("parameter_name")): e for e in self.expressions if isinstance(e, cls)})


class MaterialInstanceConstant:
    def __init__(self, name):
        self.name = name
        self.parent = None
        self.scalars, self.vectors, self.textures = {}, {}, {}

    def get_name(self):
        return self.name


class MaterialParameterCollection:
    def __init__(self, name):
        self.name = name
        self.props = {}

    def set_editor_property(self, name, value):
        self.props[name] = value

    def get_editor_property(self, name):
        return self.props[name]


class _Bag:
    """Property bag for the small structs (collection parameters)."""

    def __init__(self):
        self.props = {}

    def set_editor_property(self, name, value):
        self.props[name] = value

    def get_editor_property(self, name):
        return self.props.get(name)


class CollectionScalarParameter(_Bag):
    pass


class CustomInput(_Bag):
    pass


class CustomOutput(_Bag):
    pass


class CollectionVectorParameter(_Bag):
    pass


class MaterialFactoryNew:
    pass


class MaterialInstanceConstantFactoryNew:
    pass


class MaterialParameterCollectionFactoryNew:
    pass


class _AssetTools:
    def create_asset(self, name, folder, cls, factory):
        asset = cls(name)
        ASSETS[f"{folder}/{name}"] = asset
        return asset


class AssetToolsHelpers:
    @staticmethod
    def get_asset_tools():
        return _AssetTools()


class EditorAssetLibrary:
    @staticmethod
    def does_asset_exist(path):
        return path in ASSETS

    @staticmethod
    def load_asset(path):
        return ASSETS.get(path)

    @staticmethod
    def delete_asset(path):
        return ASSETS.pop(path, None) is not None

    @staticmethod
    def save_loaded_asset(asset, only_if_is_dirty=True):
        return True

    @staticmethod
    def save_directory(path, only_if_is_dirty=True, recursive=True):
        return True

    @staticmethod
    def does_directory_exist(path):
        return path in DIRECTORIES

    @staticmethod
    def make_directory(path):
        DIRECTORIES.add(path)
        return True


# --------------------------------------------------------------------------- MaterialEditingLibrary
def _pin(names, wanted):
    """The pin called `wanted` ("" = the first one), or None."""
    if wanted == "":
        return names[0] if names else None
    return wanted if wanted in names else None


class MaterialEditingLibrary:
    @staticmethod
    def create_material_expression(material, cls, x=0, y=0):
        if not (isinstance(cls, type) and issubclass(cls, MaterialExpression)):
            raise TypeError(f"not a material expression class: {cls!r}")
        node = cls(material)
        material.expressions.append(node)
        material.changes += 1
        return node

    @staticmethod
    def connect_material_expressions(a, a_out, b, b_in):
        out_pin = _pin(a.OUTPUTS, a_out)
        in_pin = _pin(b.INPUTS, b_in)
        if out_pin is None or in_pin is None:
            return False
        b.inputs[in_pin] = (a, out_pin)
        return True

    @staticmethod
    def connect_material_property(node, out_name, prop):
        out_pin = _pin(node.OUTPUTS, out_name)
        if out_pin is None:
            return False
        node.material.outputs[prop] = (node, out_pin)
        return True

    @staticmethod
    def layout_material_expressions(material):
        return None

    @staticmethod
    def recompile_material(material):
        """What the shader compiler would reject: unwired maths, texture samples without / with the wrong texture.
        Returns it, as the editor does since 5.8."""
        known = len(PROBLEMS)
        for e in material.expressions:
            cls = type(e).__name__
            if cls in ALL_INPUTS_REQUIRED:
                for pin in e.INPUTS:
                    if pin not in e.inputs:
                        PROBLEMS.append(f"{material.name}: {cls}.{pin} is not connected")
            if cls == "MaterialExpressionCustom":
                try:
                    _custom_reads(e)
                except ValueError as wrong:
                    PROBLEMS.append(f"{material.name}: {wrong}")
            if cls.startswith(("MaterialExpressionTextureSample", "MaterialExpressionTextureObject")):
                tex = e.props.get("texture")
                if tex is None:
                    PROBLEMS.append(f"{material.name}: texture sample without a texture")
                elif SAMPLER_FOR_KIND[tex.kind] != e.props.get("sampler_type"):
                    PROBLEMS.append(f"{material.name}: {tex.name} ({tex.kind}) sampled as {e.props.get('sampler_type')}")
        return PROBLEMS[known:]

    @staticmethod
    def get_statistics(material):
        broken = any(line.startswith(f"{material.name}:") for line in PROBLEMS)
        stats = _Bag()
        stats.props = {"num_pixel_shader_instructions": 0 if broken else 500, "num_vertex_shader_instructions": 200,
                       "num_samplers": 3, "num_pixel_texture_samples": sum(
                           type(e).__name__.startswith("MaterialExpressionTextureSample") for e in material.expressions)}
        return stats

    @staticmethod
    def set_material_instance_parent(instance, parent):
        instance.parent = parent

    @staticmethod
    def _set(instance, store, cls, name, value):
        parent = instance.parent
        if parent is None or str(name) not in parent.parameters(cls):
            PROBLEMS.append(f"{instance.name}: parent {getattr(parent, 'name', None)} has no {cls.__name__[18:]} '{name}'")
            return False
        store[str(name)] = value
        return True

    @classmethod
    def set_material_instance_scalar_parameter_value(cls, instance, name, value):
        return cls._set(instance, instance.scalars, MaterialExpressionScalarParameter, name, float(value))  # noqa: F821

    @classmethod
    def set_material_instance_vector_parameter_value(cls, instance, name, value):
        return cls._set(instance, instance.vectors, MaterialExpressionVectorParameter, name, value)  # noqa: F821

    @classmethod
    def set_material_instance_texture_parameter_value(cls, instance, name, value):
        return cls._set(instance, instance.textures, MaterialExpressionTextureSampleParameter2D, name, value)  # noqa: F821

    @staticmethod
    def clear_all_material_instance_parameters(instance):
        for store in (instance.scalars, instance.vectors, instance.textures):
            store.clear()

    @staticmethod
    def update_material_instance(instance):
        return None


# --------------------------------------------------------------------------- a finished build, to be used again
class Kept:
    """The editor's assets and log as they are now. Building the masters costs far more than most checks of them, and
    those only read the graphs: what a check does change (parameters of instances and collections, outputs and settings
    of a material, new assets) restore() puts back."""

    def __init__(self):
        self.assets, self.directories, self.problems = dict(ASSETS), set(DIRECTORIES), list(PROBLEMS)
        self.log = {k: list(v) for k, v in LOG.items()}
        self.changes = {a: a.changes for a in ASSETS.values() if isinstance(a, Material)}
        self.state = []        # (object, attribute, copy of the dict it holds)
        for a in ASSETS.values():
            for name in ("outputs", "props", "scalars", "vectors", "textures"):
                if hasattr(a, name):
                    self.state.append((a, name, dict(getattr(a, name))))
            if isinstance(a, MaterialParameterCollection):
                self.state += [(q, "props", dict(q.props)) for group in a.props.values() for q in group]
        self.parents = {a: a.parent for a in ASSETS.values() if isinstance(a, MaterialInstanceConstant)}

    def restore(self):
        """Whether everything is as it was; False if one of the graphs is no longer the one that was built."""
        if any(a.changes != n for a, n in self.changes.items()):
            return False
        for a, name, value in self.state:
            setattr(a, name, dict(value))
        for a, parent in self.parents.items():
            a.parent = parent
        for held, kept in ((ASSETS, self.assets), (DIRECTORIES, self.directories), *((LOG[k], v) for k, v in self.log.items()),
                           (PROBLEMS, self.problems)):
            held.clear()
            (held.extend if isinstance(held, list) else held.update)(kept)
        return True


# --------------------------------------------------------------------------- numeric evaluation of a graph
def _broadcast(a, b):
    """UE rule: component counts must match, or one side is a scalar."""
    if len(a) == len(b):
        return a, b
    if len(a) == 1:
        return a * len(b), b
    if len(b) == 1:
        return a, b * len(a)
    raise ValueError(f"cannot combine float{len(a)} with float{len(b)}")


def _collection_value(node):
    """Value of a CollectionParameter: whatever the collection holds at the moment."""
    want = node.props["parameter_name"]
    for group in node.props["collection"].props.values():
        for q in group:
            if str(q.get_editor_property("parameter_name")) == want:
                d = q.get_editor_property("default_value")
                return tuple(float(c) for c in d) if isinstance(d, (tuple, list)) else \
                    tuple(float(getattr(d, c)) for c in "rgba") if hasattr(d, "r") else (float(d),)
    raise NotImplementedError("evaluate: CollectionParameter")


# what a node without inputs reads of evaluate()'s arguments: (number of components, expression)
_GIVEN = {"WorldPosition": (3, "world_position"), "VertexColor": (4, "vertex_color"), "VertexNormalWS": (3, "vertex_normal"),
          "PixelNormalWS": (3, "vertex_normal"), "CameraVectorWS": (3, "camera_vector"),
          "CameraPositionWS": (3, "camera_position"), "ObjectPositionWS": (3, "object_position"),
          "DeltaTime": (1, "(delta_time,)"), "EyeAdaptation": (1, "(exposure,)"), "Time": (1, "(time,)"),
          "PixelDepth": (1, "(pixel_depth,)"), "PerInstanceRandom": (1, "(instance_random,)"),
          "SceneDepthWithoutWater": (1, "(pixel_depth if depth_behind is None else depth_behind,)")}
# expression of one component; max and min as Python's own answer them, equal and unordered values included
_PAIRS = {"Multiply": "{0} * {1}", "Add": "{0} + {1}", "Subtract": "{0} - {1}", "Divide": "{0} / {1}",
          "Max": "{1} if {1} > {0} else {0}", "Min": "{1} if {1} < {0} else {0}"}
_SINGLES = {"Saturate": "0.0 if {0} < 0.0 else 1.0 if {0} > 1.0 else {0}", "SquareRoot": "sqrt({0})", "OneMinus": "1.0 - {0}",
            "Abs": "abs({0})", "Frac": "{0} - floor({0})"}


_CUSTOM_READ = re.compile(r"Texel(\d+) = (UnpackNormalMap\()?Texture2DSampleGrad\(Tex(\d+), "
                          r"View\.MaterialTextureBilinear(?:Wraped|Clamped)Sampler, Uv, UvDx \* View\.MaterialTextureDerivativeMultiply, "
                          r"UvDy \* View\.MaterialTextureDerivativeMultiply\)(\))?;")


def _custom_reads(node):
    """A Custom node of materials.Graph.reads: [whether it unpacks a normal map, per texture]. ValueError for any other
    code, and for one whose pins or textures are not what it says (test_shader_branches compiles it for real)."""
    lines = [line.strip() for line in node.props["code"].splitlines()]
    count = sum(str(pin).startswith("Tex") for pin in node.INPUTS)
    frame = ["MaterialFloat4 Texel0 = 0;", *(f"Texel{i} = 0;" for i in range(1, count)), "[branch]", "if (When > 0.0)", "{"]
    body, tail = lines[len(frame):-2], lines[-2:]
    if lines[:len(frame)] != frame or tail != ["}", "return Texel0;"] or len(body) != count \
            or node.INPUTS != ("When", "Uv", "UvDx", "UvDy", *(f"Tex{i}" for i in range(count))) \
            or node.OUTPUTS != ("return", *(f"Texel{i}" for i in range(1, count))):
        raise ValueError("Custom node with code or pins the stand-in does not know")
    unpacks = []
    for i, line in enumerate(body):
        m = _CUSTOM_READ.fullmatch(line)
        if not m or int(m[1]) != i or int(m[3]) != i or bool(m[2]) != bool(m[4]):
            raise ValueError(f"Custom node: {line}")
        source = node.inputs.get(f"Tex{i}", (None,))[0]
        if not type(source).__name__.startswith("MaterialExpressionTextureObject"):
            raise ValueError(f"Custom node: Tex{i} is not a texture object")
        if bool(m[2]) != (source.props.get("sampler_type") == MaterialSamplerType.SAMPLERTYPE_NORMAL):
            raise ValueError(f"Custom node: {source.props['texture'].name} unpacked as what it is not")
        unpacks.append(bool(m[2]))
    return unpacks


def _compile(material, target, packed_normals):
    """A Python function of evaluate()'s arguments that computes `target`, a (node, output) of the material's graph.

    The tests ask for the same few outputs thousands of times. The graph is walked once, here: every node becomes one
    line per component, and nothing is left of the pins, the component counts and the node types when it runs. The
    values a test may change in between (parameters, the collection) are read by the code, not written into it."""
    lines, done = [], {}
    names = {"sin": math.sin, "cos": math.cos, "sqrt": math.sqrt, "floor": math.floor, "collection_value": _collection_value}

    def let(*expressions):
        """New variables with these values."""
        new = tuple(f"v{len(lines)}_{i}" for i in range(len(expressions)))
        lines.append("; ".join(f"{v} = {e}" for v, e in zip(new, expressions)))
        return new

    def unpack(count, expression):
        """New variables for the components of a tuple, which must have so many."""
        new = tuple(f"v{len(lines)}_{i}" for i in range(count))
        lines.append(f"{', '.join(new)}, = {expression}")
        return new

    def bind(value):
        name = f"n{len(names)}"
        names[name] = value
        return name

    def number(value):
        value = float(value)
        return f"({value!r})" if math.isfinite(value) else bind(value)

    def value(node, out):
        cls = type(node).__name__[len("MaterialExpression"):]
        whole = done.get(node)
        if whole is None:
            whole = done[node] = compute(node, cls)
        if cls == "Custom":
            return whole[node.OUTPUTS.index(out)]
        if cls not in ("VertexColor", "VectorParameter", "TextureSample", "TextureSampleParameter2D") or out == "RGBA":
            return whole
        return whole[:3] if out in ("", "RGB") else (whole["RGBA".index(out)],)

    def pin(node, name):
        if name not in node.inputs:
            raise ValueError(f"{type(node).__name__}.{name} is not connected")
        return value(*node.inputs[name])

    def compute(node, cls):
        if cls == "PixelNormalWS" and MaterialProperty.MP_NORMAL in material.outputs:
            raise NotImplementedError("evaluate: PixelNormalWS of a material with a normal of its own")
        if cls in _GIVEN:
            return let(*(f"float({v})" for v in unpack(*_GIVEN[cls])))
        if cls == "PerInstanceCustomData":
            index = int(node.props.get("data_index", 0))
            return let(f"float(custom_data[{index}]) if {index} < len(custom_data) else "
                       + number(node.props.get("const_default_value", 0.0)))
        if cls == "DepthFade":
            return pin(node, "Opacity")
        if cls == "VertexInterpolator":
            return pin(node, "VS")
        if cls == "SceneTexture":
            return let(*(f"float({v})" for v in unpack(4, f"scene[{node.props['scene_texture_id'].split('.')[1]!r}]")))
        if cls == "Custom":
            # (the sampler repeats the texture, so the fraction of a UV is the UV: the functions of the tests do not repeat)
            uv = node.inputs["Uv"][0]
            if not type(uv).__name__.endswith("Saturate" if "Clamped" in node.props["code"] else "Frac"):
                raise ValueError("Custom node: Uv is not the fraction of a UV, or it is clamped and not within 0..1")
            (when,), (u, v), out = pin(node, "When"), pin(uv, "Input")[:2], []
            for i, unpack_normal in enumerate(_custom_reads(node)):
                name = node.inputs[f"Tex{i}"][0].props["texture"].name
                texel = unpack(4, f"textures[{name!r}]({u}, {v}) if {when} > 0.0 else (0.0, 0.0, 0.0, 0.0)")
                if packed_normals and unpack_normal:
                    x, y = let(*(f"{c} * 2.0 - 1.0 if {when} > 0.0 else 0.0" for c in texel[:2]))
                    texel = (x, y, *let(f"sqrt(max(1.0 - {x} * {x} - {y} * {y}, 0.0)) if {when} > 0.0 else 0.0"), "1.0")
                out.append(texel)
            return out
        if cls in ("DDX", "DDY"):
            return tuple("(0.0)" for _ in pin(node, "Value"))       # (only where a texture is read, whose mips are not ours)
        if cls == "CrossProduct":
            a, b = pin(node, "A"), pin(node, "B")
            return let(*(f"{a[i]} * {b[j]} - {a[j]} * {b[i]}" for i, j in ((1, 2), (2, 0), (0, 1))))
        if cls == "TextureCoordinate":
            uv = unpack(2, f"uvs.get({int(node.prop('coordinate_index'))}, (0.0, 0.0))")
            return let(*(f"float({v})" for v in uv))
        if cls == "Constant":
            return (number(node.prop("r")),)
        if cls == "Constant3Vector":
            return tuple(number(c) for c in node.props["constant"].rgba()[:3])
        if cls in ("ScalarParameter", "VectorParameter"):
            name, own = str(node.prop("parameter_name")), bind(node.props)
            held = "scalars" if cls == "ScalarParameter" else "vectors"
            read = f"({held}[{name!r}] if {name!r} in {held} else {own}['default_value'])"
            return let(f"float{read}") if held == "scalars" else unpack(4, f"{read}.rgba()")
        if cls in ("TextureSample", "TextureSampleParameter2D"):
            u, v = pin(node, "UVs")[:2]
            texel = unpack(4, f"textures[{node.props['texture'].name!r}]({u}, {v})")
            if packed_normals and node.props.get("sampler_type") == MaterialSamplerType.SAMPLERTYPE_NORMAL:
                # UnpackNormalMap: two channels, 0..1 -> -1..1, and the third worked out from them
                x, y = let(f"{texel[0]} * 2.0 - 1.0", f"{texel[1]} * 2.0 - 1.0")
                texel = (x, y, *let(f"sqrt(max(1.0 - {x} * {x} - {y} * {y}, 0.0))"), "1.0")
            return texel
        if cls == "Panner":
            coord = pin(node, "Coordinate")
            t = pin(node, "Time")[0] if "Time" in node.inputs else "float(time)"
            return let(*(f"{c} + {number(node.prop(speed))} * {t}" for c, speed in zip(coord[:2], ("speed_x", "speed_y"))))
        if cls == "ComponentMask":
            src = pin(node, "Input")
            return tuple(src[i] for i, c in enumerate("rgba") if node.props.get(c) and i < len(src))
        if cls == "AppendVector":
            return pin(node, "A") + pin(node, "B")
        if cls in _PAIRS:
            a, b = _broadcast(pin(node, "A"), pin(node, "B"))
            return let(*(_PAIRS[cls].format(x, y) for x, y in zip(a, b)))
        if cls == "DotProduct":
            a, b = _broadcast(pin(node, "A"), pin(node, "B"))
            return let("sum((" + "".join(f"{x} * {y}, " for x, y in zip(a, b)) + "))")
        if cls == "LinearInterpolate":
            a, b = _broadcast(pin(node, "A"), pin(node, "B"))
            alpha = pin(node, "Alpha")
            a, alpha = _broadcast(a, alpha)
            b, alpha = _broadcast(b, alpha)
            return let(*(f"{x} + ({y} - {x}) * {k}" for x, y, k in zip(a, b, alpha)))
        if cls in ("Sine", "Cosine"):
            period, fn = float(node.prop("period")), "sin" if cls == "Sine" else "cos"
            # UMaterialExpressionSine: sin(Input * 2 pi / Period) for a positive period, else sin(Input)
            turn = f" * 2.0 * {math.pi!r} / {period!r}" if period > 0.0 else ""
            return let(*(f"{fn}({x}{turn})" for x in pin(node, "Input")))
        if cls in _SINGLES:
            return let(*(_SINGLES[cls].format(x) for x in pin(node, "Input")))
        if cls == "Transform":
            if (node.prop("transform_source_type"), node.prop("transform_type")) != (
                    MaterialVectorCoordTransformSource.TRANSFORMSOURCE_TANGENT, MaterialVectorCoordTransform.TRANSFORM_WORLD):
                raise NotImplementedError("evaluate: Transform other than tangent to world")
            v = pin(node, "Input")
            t, b, n = (unpack(3, held) for held in ("tangents[0]", "tangents[1]", "vertex_normal"))
            return let(*(f"{v[0]} * {t[i]} + {v[1]} * {b[i]} + {v[2]} * {n[i]}" for i in range(3)))
        if cls == "Normalize":
            v = pin(node, "VectorInput")
            length, = let("sqrt(sum((" + "".join(f"{x} * {x}, " for x in v) + "))) or 1.0")
            return let(*(f"{x} / {length}" for x in v))
        if cls == "CollectionParameter":
            return unpack(len(_collection_value(node)), f"collection_value({bind(node)})")
        raise NotImplementedError(f"evaluate: {cls}")

    result = value(*target)
    exec("def run(scalars, vectors, world_position, time, textures, uvs, pixel_depth, vertex_color, vertex_normal, tangents, scene, "
         "exposure, camera_vector, custom_data, camera_position, object_position, delta_time, depth_behind, instance_random):\n "
         + "\n ".join([*lines, f"return ({', '.join(result)},)"]), names)
    return names["run"]


def evaluate(asset, prop, world_position=(0.0, 0.0, 0.0), time=0.0, textures=None, uvs=None, pixel_depth=1000.0,
             vertex_color=(1.0, 1.0, 1.0, 1.0), vertex_normal=(0.0, 0.0, 1.0),
             tangents=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), scene=None, exposure=1.0, camera_vector=(0.0, 0.0, 1.0),
             packed_normals=False, custom_data=(), camera_position=(0.0, 0.0, 300.0),
             object_position=(0.0, 0.0, 0.0), delta_time=1.0 / 30.0, depth_behind=None, instance_random=0.0):
    """Value (tuple of floats) the graph feeds into material property `prop`.

    asset: a Material, or a MaterialInstanceConstant (its parameter overrides are applied).
    textures: texture name -> fn(u, v) -> (r, g, b, a), called once per sample node; uvs: texture coordinate index -> (u, v).
    packed_normals: the functions of normal maps return texels (0..1), not the vector the sampler makes of them.
    custom_data: per-instance custom data floats. Nothing stands close behind the surface (DepthFade lets all through).
    scene: SceneTextureId member name -> (r, g, b, a), for post-process materials; exposure: EyeAdaptation.
    depth_behind: depth of what is seen through single layer water (None: right behind its surface).
    Only the node types the tested graphs use are implemented; anything else raises NotImplementedError.
    """
    instance = asset if isinstance(asset, MaterialInstanceConstant) else None
    material = asset.parent if instance else asset
    target = material.outputs[prop]
    run = material.derived((target, packed_normals, MaterialProperty.MP_NORMAL in material.outputs),
                           lambda: _compile(material, target, packed_normals))
    return run(instance.scalars if instance else {}, instance.vectors if instance else {}, world_position, time, textures or {},
               uvs or {}, pixel_depth, vertex_color, vertex_normal, tangents, scene, exposure, camera_vector, custom_data,
               camera_position, object_position, delta_time, depth_behind, instance_random)
