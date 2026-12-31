"""A stand-in for the editor's `unreal` module that builds the level into memory.

`build_level()` runs the real editor scripts (duel_academy/build.py -> level.py, the "Rebuild Level Only" path) and returns
what they spawned: every actor with its class, transform, components and properties. The tests therefore see the island as the
level builder makes it, not as a second reading of layout.json would.

Strict where the editor only writes a line into its log:

* the module's own classes (ADADoor, ADAEmitter ...), their properties, enum members and functions come from the C++ headers
  (reflect.py); an unknown name or a value of the wrong kind is a PROBLEM;
* of the engine, only the classes, properties and functions listed below exist, because nothing here can look them up. A new
  one belongs in the lists once it is known to be right.
"""

from __future__ import annotations

import importlib
import math
import re
import sys
import types
from pathlib import Path

import reflect

REPO = Path(__file__).resolve().parents[2]
PROJECT = REPO / "DuelAcademyIsland"
ASSETS_DIR = PROJECT / "SourceAssets"

# engine class -> the component classes it is spawned with
ACTORS = {
    "StaticMeshActor": ["StaticMeshComponent"], "DirectionalLight": ["DirectionalLightComponent"],
    "SkyLight": ["SkyLightComponent"], "SkyAtmosphere": ["SkyAtmosphereComponent"],
    "ExponentialHeightFog": ["ExponentialHeightFogComponent"], "VolumetricCloud": ["VolumetricCloudComponent"],
    "PostProcessVolume": [], "DecalActor": ["DecalComponent"], "PointLight": ["PointLightComponent"],
    "SpotLight": ["SpotLightComponent"], "TextRenderActor": ["TextRenderComponent"], "PlayerStart": [],
    "NavMeshBoundsVolume": [],
}
COMPONENT_BASES = {"SpotLightComponent": "PointLightComponent",
                   "HierarchicalInstancedStaticMeshComponent": "InstancedStaticMeshComponent",
                   "InstancedStaticMeshComponent": "StaticMeshComponent"}
PROPERTIES = {
    "Actor": {"tags"},
    "PostProcessVolume": {"unbound", "settings"},
    "DirectionalLightComponent": {"intensity", "atmosphere_sun_light", "atmosphere_sun_light_index", "light_color",
                                  "dynamic_shadow_distance_movable_light", "light_source_angle", "cast_cloud_shadows",
                                  "cloud_scattered_luminance_scale", "cast_shadows"},
    "SkyLightComponent": {"real_time_capture", "intensity"},
    "ExponentialHeightFogComponent": {"fog_density", "fog_height_falloff", "enable_volumetric_fog",
                                      "volumetric_fog_scattering_distribution", "start_distance"},
    "StaticMeshComponent": {"cast_shadow", "hidden_in_game", "visible", "ld_max_draw_distance", "shadow_cache_invalidation_behavior",
                            "world_position_offset_disable_distance"},
    "HierarchicalInstancedStaticMeshComponent": {"shadow_cache_invalidation_behavior", "affect_distance_field_lighting",
                                                 "world_position_offset_disable_distance"},
    "TextRenderComponent": {"cast_shadow", "ld_max_draw_distance"},
    "PointLightComponent": {"source_radius", "max_draw_distance", "max_distance_fade_range", "volumetric_scattering_intensity"},
    "SpotLightComponent": {"source_radius", "inner_cone_angle", "outer_cone_angle", "max_draw_distance", "max_distance_fade_range",
                           "volumetric_scattering_intensity"},
    "DecalComponent": {"decal_size", "fade_screen_size"},
    "StaticMesh": {"positive_bounds_extension", "negative_bounds_extension"},
    "WorldSettings": {"default_game_mode", "kill_z"},
    "WeightedBlendables": {"array"},
}
# (settings are saved as override_<name> and <name>)
POST_PROCESS = {"auto_exposure_min_brightness", "auto_exposure_max_brightness", "auto_exposure_bias", "bloom_intensity",
                "vignette_intensity", "auto_exposure_speed_up", "auto_exposure_speed_down"}
FUNCTIONS = {
    "StaticMeshComponent": {"set_static_mesh", "set_collision_enabled", "set_material", "set_mobility",
                            "set_collision_response_to_channel"},
    "PointLightComponent": {"set_mobility", "set_intensity_units", "set_intensity", "set_attenuation_radius",
                            "set_light_color", "set_cast_shadows", "set_visibility"},
    "DirectionalLightComponent": {"set_mobility"}, "SkyLightComponent": {"set_mobility"},
    "TextRenderComponent": {"set_text", "set_world_size", "set_text_render_color", "set_horizontal_alignment",
                            "set_vertical_alignment"},
    "BoxComponent": {"set_box_extent"}, "DecalComponent": {"set_decal_material"},
}
ENUMS = {
    "ComponentMobility": ("STATIC", "STATIONARY", "MOVABLE"),
    "CollisionEnabled": ("NO_COLLISION", "QUERY_ONLY", "PHYSICS_ONLY", "QUERY_AND_PHYSICS"),
    "CollisionChannel": ("ECC_CAMERA", "ECC_VISIBILITY", "ECC_PAWN"),
    "CollisionResponseType": ("ECR_IGNORE", "ECR_OVERLAP", "ECR_BLOCK"),
    "LightUnits": ("UNITLESS", "CANDELAS", "LUMENS"),
    "HorizTextAligment": ("EHTA_LEFT", "EHTA_CENTER", "EHTA_RIGHT"),
    "VerticalTextAligment": ("EVRTA_TEXT_TOP", "EVRTA_TEXT_CENTER", "EVRTA_TEXT_BOTTOM", "EVRTA_QUAD_TOP"),
    "AppMsgType": ("OK",),
    "ShadowCacheInvalidationBehavior": ("AUTO", "ALWAYS", "RIGID", "STATIC"),
    # (read when materials.py is imported)
    "MaterialSamplerType": ("SAMPLERTYPE_COLOR", "SAMPLERTYPE_LINEAR_COLOR", "SAMPLERTYPE_NORMAL", "SAMPLERTYPE_MASKS"),
}


# --------------------------------------------------------------------------- values
class Vector:
    __slots__ = ("x", "y", "z")

    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)

    def __sub__(self, o):
        return Vector(self.x - o.x, self.y - o.y, self.z - o.z)

    def __add__(self, o):
        return Vector(self.x + o.x, self.y + o.y, self.z + o.z)

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __repr__(self):
        return f"({self.x:g}, {self.y:g}, {self.z:g})"


class Vector2D:
    __slots__ = ("x", "y")

    def __init__(self, x=0.0, y=0.0):
        self.x, self.y = float(x), float(y)

    def __iter__(self):
        return iter((self.x, self.y))


class Rotator:
    __slots__ = ("roll", "pitch", "yaw")

    def __init__(self, roll=0.0, pitch=0.0, yaw=0.0):
        self.roll, self.pitch, self.yaw = float(roll), float(pitch), float(yaw)

    def __iter__(self):
        return iter((self.pitch, self.yaw, self.roll))


class Transform:
    __slots__ = ("translation", "rotation", "scale3d")

    def __init__(self, location=None, rotation=None, scale=None):
        self.translation, self.rotation, self.scale3d = location or Vector(), rotation or Rotator(), scale or Vector(1, 1, 1)


class Color:
    def __init__(self, b=0, g=0, r=0, a=0):
        for v in (r, g, b, a):
            if not isinstance(v, int) or not 0 <= v <= 255:
                raise TypeError(f"Color: {v!r} is no byte")
        self.r, self.g, self.b, self.a = r, g, b, a


class LinearColor:
    def __init__(self, r=0.0, g=0.0, b=0.0, a=1.0):
        self.r, self.g, self.b, self.a = float(r), float(g), float(b), float(a)


def axes(rotation):
    """The three axes of an FRotator (FRotationMatrix), as rows."""
    p, y, r = (math.radians(a) for a in rotation)
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    return ((cp * cy, cp * sy, sp), (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp),
            (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))


def _rotator(m):
    """FMatrix::Rotator()."""
    x, y, z = m
    pitch, yaw = math.atan2(x[2], math.hypot(x[0], x[1])), math.atan2(x[1], x[0])
    side = (-math.sin(yaw), math.cos(yaw), 0.0)
    return Rotator(roll=math.degrees(math.atan2(sum(a * b for a, b in zip(z, side)), sum(a * b for a, b in zip(y, side)))),
                   pitch=math.degrees(pitch), yaw=math.degrees(yaw))


class MathLibrary:
    @staticmethod
    def compose_rotators(a, b):
        """The rotation a, then b."""
        ma, mb = axes(a), axes(b)
        return _rotator([[sum(row[k] * mb[k][c] for k in range(3)) for c in range(3)] for row in ma])


# --------------------------------------------------------------------------- objects
class _World:
    """State of one build."""

    def __init__(self, bounds=None):
        self.log, self.warnings, self.errors, self.problems = [], [], [], []
        self.actors, self.assets, self.bounds = [], {}, bounds
        self.settings = None
        self.saved = False


STATE = _World()


def problem(text):
    if text not in STATE.problems:
        STATE.problems.append(text)


class Object:
    """An engine object: properties by name, checked against what its class has."""
    kind = "Object"

    def __init__(self, name=""):
        self.name, self.props, self.calls = name, {}, {}

    def allowed(self):
        return PROPERTIES.get(self.kind, set())

    def set_editor_property(self, name, value):
        if name not in self.allowed():
            problem(f"{self.kind} has no property {name}")
            raise AttributeError(f"{self.kind}: failed to find property '{name}'")
        self.props[name] = value

    def get_editor_property(self, name):
        if name not in self.allowed():
            raise AttributeError(f"{self.kind}: failed to find property '{name}'")
        return self.props.get(name)

    def get_name(self):
        return self.name

    def get_path_name(self):
        return self.name

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if name in FUNCTIONS.get(self.kind, ()):
            def call(*args):
                # (a call by its first argument where it is made once per channel)
                self.calls[(name, args[0]) if name == "set_collision_response_to_channel" else name] = args
            return call
        raise AttributeError(f"{self.kind} has no {name}")


class StaticMesh(Object):
    kind = "StaticMesh"
    static_materials = ()

    def __init__(self, name, entry):
        super().__init__(name)
        self.entry = entry

    def get_bounds(self):
        lo, hi = STATE.bounds(self.name)
        return types.SimpleNamespace(origin=Vector(*[(a + b) / 2 for a, b in zip(lo, hi)]),
                                     box_extent=Vector(*[(b - a) / 2 for a, b in zip(lo, hi)]))


class PostProcessSettings(Object):
    kind = "PostProcessSettings"

    def allowed(self):
        return POST_PROCESS | {"override_" + n for n in POST_PROCESS} | {"weighted_blendables"}


class WeightedBlendables(Object):
    kind = "WeightedBlendables"


class WeightedBlendable:
    def __init__(self, weight=0.0, object=None):  # noqa: A002 - the engine's name
        self.weight, self.object = weight, object


def _component(kind):
    c = Object(kind)
    c.kind = kind
    return c


# C++ type -> what Python may give it
_NUMBER = (int, float)
_ACCEPTS = {"float": _NUMBER, "double": _NUMBER, "int32": int, "uint8": int, "bool": bool, "FString": str, "FName": str,
            "FText": str, "FVector": Vector, "FVector2D": Vector2D, "FRotator": Rotator, "FLinearColor": LinearColor}


def _fits(cpp, value):
    """What is wrong with a value for a C++ property, or None."""
    cpp = re.sub(r"\b(const|class|enum)\b", "", cpp).strip()
    if m := re.fullmatch(r"TArray<\s*(.+?)\s*>", cpp):
        if not isinstance(value, (list, tuple)):
            return "a list"
        return next((w for w in (_fits(m.group(1), v) for v in value) if w), None)
    if m := re.fullmatch(r"(?:TEnumAsByte<\s*)?E(\w+)(?:\s*>)?", cpp):
        return None if str(value).startswith(m.group(1) + ".") else f"a {m.group(1)}"
    if cpp in _ACCEPTS:
        kind = _ACCEPTS[cpp]
        if not isinstance(value, kind) or (isinstance(value, bool) and kind is not bool):
            return cpp
        if isinstance(value, float) and not math.isfinite(value):
            return "a finite number"
        if isinstance(value, (Vector, Vector2D)) and not all(map(math.isfinite, value)):
            return "finite numbers"
    return None


class Actor(Object):
    def __init__(self, kind, location, rotation):
        super().__init__(kind)
        self.kind, self.location, self.rotation, self.scale = kind, location, rotation, Vector(1, 1, 1)
        self.label, self.folder, self.instances = "", "", None
        self.hidden = False
        self.native = kind in reflect.module()[0]
        self.table = reflect.properties(kind) if self.native else {}
        kinds = list(ACTORS.get(kind, ()))
        self.parts = {}
        for name, (cpp, _, _) in self.table.items():
            if m := re.search(r"U(\w+Component)\b", cpp):
                self.parts[name] = _component(m.group(1))
        self.parts.update({k: _component(k) for k in kinds})
        if kind == "PostProcessVolume":
            self.props["settings"] = PostProcessSettings()

    def allowed(self):
        return PROPERTIES["Actor"] | PROPERTIES.get(self.kind, set())

    def set_editor_property(self, name, value):
        if name in self.table:
            cpp, _, how = self.table[name]
            if not re.search(r"\bEdit\w+", how):
                problem(f"{self.kind}.{name} is not editable (UPROPERTY({how}))")
                raise AttributeError(f"{self.kind}: property '{name}' cannot be edited")
            if wrong := _fits(cpp, value):
                problem(f"{self.kind}.{name} wants {wrong}, got {value!r}")
                raise TypeError(f"{self.kind}: {name} wants {wrong}")
            self.props[name] = value
            return
        super().set_editor_property(name, value)

    # -- what the level builder calls
    def set_actor_label(self, label):
        self.label = label

    def set_folder_path(self, path):
        self.folder = path

    def set_actor_scale3d(self, scale):
        self.scale = scale

    def set_actor_rotation(self, rotation, _teleport):
        self.rotation = rotation

    def set_actor_location(self, location, _sweep, _teleport):
        self.location = location

    def set_actor_hidden_in_game(self, hidden):
        self.hidden = hidden

    def set_actor_transform(self, t, _sweep, _teleport):
        self.location, self.rotation, self.scale = t.translation, t.rotation, t.scale3d

    def get_actor_location(self):
        return self.location

    def get_actor_bounds(self, _colliding):
        return self.location, Vector(100.0, 100.0, 100.0)          # (only asked of a fresh volume: UE's default brush)

    def get_component_by_class(self, cls):
        want = cls.kind
        for part in self.parts.values():
            kind = part.kind
            while kind:
                if kind == want:
                    return part
                kind = COMPONENT_BASES.get(kind)
        return None

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        parts = self.__dict__.get("parts", {})
        short = {"static_mesh_component": "StaticMeshComponent", "decal": "DecalComponent"}.get(name)
        if short in parts:
            return parts[short]
        if self.__dict__.get("native"):
            known, kind = reflect.module()[0], self.kind
            while kind in known:
                if name in known[kind]["functions"]:
                    return lambda *args: self._native_call(name, args)
                kind = known[kind]["base"]
        raise AttributeError(f"{self.kind} has no {name}")

    def _native_call(self, name, args):
        if name == "set_instances":
            self.instances = args
        else:
            self.calls.setdefault(name, []).append(args)
        return True


# --------------------------------------------------------------------------- the module
class _Kind:
    """A class object of the module: only its name matters."""

    def __init__(self, kind):
        self.kind = kind


class _Actors:
    @staticmethod
    def spawn_actor_from_class(cls, location, rotation=None):
        actor = Actor(cls.kind, location, rotation or Rotator())
        STATE.actors.append(actor)
        return actor

    @staticmethod
    def get_all_level_actors():
        return list(STATE.actors)

    @staticmethod
    def destroy_actor(actor):
        STATE.actors.remove(actor)


class _LevelEditor:
    @staticmethod
    def load_level(_path):
        return True

    @staticmethod
    def new_level(_path, _partitioned=False):
        return True

    @staticmethod
    def save_current_level():
        STATE.saved = True
        return True


class _Editor:
    @staticmethod
    def get_editor_world():
        settings = STATE.settings = STATE.settings or _component("WorldSettings")
        return types.SimpleNamespace(get_world_settings=lambda: settings)


class EditorAssetLibrary:
    @staticmethod
    def does_asset_exist(path):
        return str(path) in STATE.assets

    @staticmethod
    def load_asset(path):
        return STATE.assets.get(str(path))

    @staticmethod
    def does_directory_exist(_path):
        return True

    @staticmethod
    def make_directory(_path):
        return True

    @staticmethod
    def list_assets(_folder, recursive=True, include_folder=False):
        return []

    @staticmethod
    def save_directory(_path, only_if_is_dirty=True, recursive=True):
        return True


class ScopedSlowTask:
    def __init__(self, work, text=""):
        self.work = work

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def make_dialog(self, _can_cancel):
        pass

    def enter_progress_frame(self, _work=1.0, _text=""):
        pass

    def should_cancel(self):
        return False


def _module():
    u = types.ModuleType("unreal")
    for cls in (Vector, Vector2D, Rotator, Transform, Color, LinearColor, MathLibrary, EditorAssetLibrary, ScopedSlowTask,
                WeightedBlendables, WeightedBlendable):
        setattr(u, cls.__name__, cls)
    kinds = set(ACTORS) | set(COMPONENT_BASES) | {k for k in PROPERTIES if k.endswith("Component")} | set(FUNCTIONS)
    for kind in sorted(kinds):
        setattr(u, kind, _Kind(kind))
    classes, enums = reflect.module()
    for kind in classes:
        setattr(u, kind, _Kind(kind))
    for name, members in {**{k: list(v) for k, v in ENUMS.items()}, **enums}.items():
        setattr(u, name, type(name, (), {m: f"{name}.{m}" for m in members}))
    systems = {"EditorActorSubsystem": _Actors, "LevelEditorSubsystem": _LevelEditor, "UnrealEditorSubsystem": _Editor}
    for name, cls in systems.items():
        setattr(u, name, cls)
    # (looked up when materials.py is imported; the level build calls nothing of it)
    u.MaterialEditingLibrary = types.SimpleNamespace()
    u.get_editor_subsystem = lambda cls: cls()
    u.log = lambda m: STATE.log.append(str(m))
    u.log_warning = lambda m: STATE.warnings.append(str(m))
    u.log_error = lambda m: STATE.errors.append(str(m))
    u.Paths = types.SimpleNamespace(project_dir=lambda: str(PROJECT), convert_relative_path_to_full=lambda p: p)
    return u


def _register(manifest, palette):
    """The content browser after an import: what the importer makes of SourceAssets."""
    root = "/Game/DuelAcademy"
    for e in manifest:
        STATE.assets[f"{root}/Meshes/{e['folder']}/{e['name']}"] = StaticMesh(e["name"], e)
    for name in palette:
        STATE.assets[f"{root}/Materials/MI_{name}"] = Object(f"MI_{name}")
    source = (PROJECT / "Content" / "Python" / "duel_academy" / "materials.py").read_text(encoding="utf-8")
    for name in set(re.findall(r'["\'/](M_DA_\w+|PP_DA_\w+|MPC_\w+)["\']', source)):
        STATE.assets[f"{root}/Materials/{name}"] = Object(name)
    for path in (ASSETS_DIR / "Textures").glob("*.png"):
        STATE.assets[f"{root}/Textures/{path.stem}"] = Object(path.stem)
    for path in (ASSETS_DIR / "Audio").glob("*.*"):
        STATE.assets[f"{root}/Audio/{path.stem}"] = Object(path.stem)
    STATE.assets[f"{root}/Maps/DuelAcademyIsland"] = Object("DuelAcademyIsland")


def build_level(bounds):
    """Run the level build; bounds(mesh name) -> (lo, hi) in cm of the imported mesh. Returns the _World with everything in it."""
    global STATE
    from duel_academy_loader import scripts
    STATE = _World(bounds)
    fake, kept = _module(), sys.modules.get("unreal")
    with scripts(fake) as build:
        common = importlib.import_module("duel_academy.common")
        _register(common.load_json("assets.json"), common.load_json("materials.json"))
        # Licensed packs may be installed on one machine and not on another: the tests always see the native meshes.
        level = importlib.import_module("duel_academy.level")
        level.fab_nature = level.fab_props = lambda: None
        done = build.rebuild_level(interactive=False)
    assert sys.modules.get("unreal") is kept
    if not done:
        raise RuntimeError("the level build gave up: " + "; ".join(STATE.errors[-3:]))
    return STATE
