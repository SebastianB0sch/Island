"""
Builds the Duel Academy master materials (node graphs created in code) and one
Material Instance per palette entry (Data/materials.json).

Masters (in /Game/DuelAcademy/Materials):
  M_DA_Master      opaque PBR: Tint * detail texture * weather in metres of the world, detail normal
  M_DA_Foliage     two-sided, light shines through; sways in gusts, near the camera only (world position offset)
  M_DA_Glass       translucent glass
  M_DA_Emissive    glowing surfaces; brighter at night (MPC NightFactor)
  M_DA_Water       single layer water of the sea and the lake: Gerstner waves from Data/water.json (world
                   position offset + analytic normal, the same formulas as Source/.../DAWaterWaves.h), wind
                   ripples in four bands that each run at their own speed, a roughness made of the waves too far
                   away to see, shoreline foam and shallow-water tint from T_WaterShore, whitecaps with trails
  M_DA_PoolWater   single layer water of basins (fountain pools, hot springs): detail ripples + rain rings +
                   caustics on the floor
  M_DA_River       single layer water flowing along the river ribbons' UVs, white water from UV1
  M_DA_Lava        panning emissive lava
  M_DA_Hologram    additive hologram (duel monsters, markers)
  M_DA_Smoke       translucent puffs, opacity from per-instance custom data
  M_DA_Beam        additive light beam
  M_DA_Waterfall   the waterfall: the M_DA_WaterFlow graph with heavier, faster, more opaque defaults
  M_DA_WaterFlow   fountain water (sheets, jets, foam): world-aligned, so no UVs - vertical faces stream
                   along world Z (FlowSpeed, < 0 = rising jets), flat faces churn; glints, soft contact, wobble
  M_DA_RapidSpray  drops thrown up by the white water of the rivers (SM_RapidSpray)
  M_DA_WetStone    decal: boulders and piers dark and glossy up to a hand above the water
  M_DA_WetFalls    decal: rock and bank soaked by the spray of the falls
  M_DA_SurfSpray   spray that a breaking crest throws up (SM_SurfSpray, in time with M_DA_Water's breakers)
  M_DA_Spray       droplets of ADAEmitter's Spray / Jet kinds and its fireflies (opacity from per-instance
                   custom data, Glow = emissive strength)
  M_DA_Terrain     splat-mapped terrain (8 layers); wet shoreline, darker submerged ground and daytime
                   caustics under water from T_WaterShore / T_Caustics
  M_DA_Toon        anime cast, interiors and furniture: BaseTex * Tint (* optional detail texture) with a flat
                   "fill" light (cel look), dimmer at night
  M_DA_ToonMasked  same, alpha-masked + two-sided (hair cards, eyelashes, cut-out clothes)
  M_DA_ToonWhole, M_DA_PBRFoliageWhole   two-sided like M_DA_ToonMasked and M_DA_PBRFoliage, for textures without a hole
                   (palette "holes": false): opaque, so that the graphics card does not test every pixel
  M_DA_Outline     unlit ink line of the inverted-hull outlines (cast and furniture)
  M_DA_Cel         anime cast (cast.json kind "cel", Tools/dai/anime/cel.py): lit base colour without specular
                   (no plastic sheen), a rim light on the side the key light comes from and an "angel ring"
                   highlight on hair; M_DA_CelMasked is the alpha-masked two-sided variant
  PP_DA_Cel        post-process (stencil 1 = the cast, set by UDAAvatarComponent): bands the real scene lighting
                   (Lumen GI, shadows, lamps, night) on the cast into a lit and a shadow tone with a saturated,
                   cooler shadow colour - the cel look without giving up the engine's lighting
  MPC_DuelAcademy  NightFactor / TimeOfDay / SunDirection (driven by ADAIslandManager)
"""

import math

import unreal

from . import common as C
from . import draw_rules

MEL = unreal.MaterialEditingLibrary


class Graph:
    """Tiny helper around MaterialEditingLibrary."""

    def __init__(self, name, folder=C.MAT_DIR):
        path = f"{folder}/{name}"
        if C.exists(path):
            unreal.EditorAssetLibrary.delete_asset(path)
        self.mat = C.asset_tools().create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())
        self.name = name
        self.x = -1600
        self.y = 0
        self.branching = False       # whether reads() may skip (_built_with_branches)
        self.broken = []             # what the editor would not set or connect

    def node(self, cls, **props):
        n = MEL.create_material_expression(self.mat, cls, self.x, self.y)
        self.y += 140
        if self.y > 2400:
            self.y = 0
            self.x += 320
        for k, v in props.items():
            try:
                n.set_editor_property(k, v)
            except Exception as e:  # noqa: BLE001
                self.broken.append(f"{cls.__name__}.{k}: {e}")
                C.warn(f"{self.name}: {cls.__name__}.{k}: {e}")
        return n

    # ---- typed shortcuts
    def scalar(self, name, value):
        return self.node(unreal.MaterialExpressionScalarParameter, parameter_name=name, default_value=float(value))

    def vector(self, name, rgb, a=1.0):
        return self.node(unreal.MaterialExpressionVectorParameter, parameter_name=name, default_value=C.lc(rgb, a))

    def const(self, v):
        return self.node(unreal.MaterialExpressionConstant, r=float(v))

    def const3(self, rgb):
        return self.node(unreal.MaterialExpressionConstant3Vector, constant=C.lc(rgb))

    def tex(self, name, texture, sampler, uv=None, param=True, clamp=False):
        """clamp: shared clamping sampler instead of the shared wrapping one - for the island-wide maps, which
        are also looked up outside the island (the open sea must not repeat the island's shoreline)."""
        cls = unreal.MaterialExpressionTextureSampleParameter2D if param else unreal.MaterialExpressionTextureSample
        props = dict(texture=texture, sampler_type=sampler)
        if param:
            props["parameter_name"] = name
        n = self.node(cls, **props)
        try:
            n.set_editor_property("sampler_source", unreal.SamplerSourceMode.SSM_CLAMP_WORLD_GROUP_SETTINGS if clamp
                                  else unreal.SamplerSourceMode.SSM_WRAP_WORLD_GROUP_SETTINGS)
        except Exception:  # noqa: BLE001
            pass
        if uv is not None:
            self.link(uv, "", n, "UVs")
        return n

    def reads(self, when, uv, textures, clamp=False):
        """Textures read at `uv` only where `when` > 0: [RGBA node per (name or "", texture, sampler type)], all 0 elsewhere.

        A texture sample of the material editor is read on every pixel, whatever is done with it. Of the ground's eight
        layers a spot shows 1.3 on average, so the large materials spend nearly all their reads on what nobody sees. A
        branch of the shader does skip them; inside one the size of a pixel on the texture must be handed over (UvDx,
        UvDy), or the card could not tell which mip to take.
        Without branching (the editor or the compiler would not have it, _built_with_branches) these are ordinary samples,
        and the caller multiplies them by something that is 0 there either way. clamp: see tex()."""
        if not self.branching:
            return [self.tex(name, tex, kind, uv, param=bool(name), clamp=clamp) for name, tex, kind in textures]
        n = self.node(unreal.MaterialExpressionCustom, description="Read where seen")
        pins, more = [], []
        for pin in ("When", "Uv", "UvDx", "UvDy", *(f"Tex{i}" for i in range(len(textures)))):
            pins.append(unreal.CustomInput())
            pins[-1].set_editor_property("input_name", pin)
        for i in range(1, len(textures)):
            more.append(unreal.CustomOutput())
            more[-1].set_editor_property("output_name", f"Texel{i}")
            more[-1].set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT4)
        for prop, value in (("code", branch_code([kind == S_NRM for _, _, kind in textures], clamp)), ("inputs", pins),
                            ("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT4), ("additional_outputs", more)):
            n.set_editor_property(prop, value)
        self.link(when, "", n, "When")
        # (the fraction: a position in the world is a pair of floats in UE 5, this is a plain one - and as exact)
        self.link(self.one_input(unreal.MaterialExpressionSaturate if clamp else unreal.MaterialExpressionFrac, uv), "", n, "Uv")
        self.link(self.one_input(unreal.MaterialExpressionDDX, uv), "", n, "UvDx")
        self.link(self.one_input(unreal.MaterialExpressionDDY, uv), "", n, "UvDy")
        for i, (name, tex, kind) in enumerate(textures):
            if name:
                src = self.node(unreal.MaterialExpressionTextureObjectParameter, parameter_name=name, texture=tex, sampler_type=kind)
            else:
                src = self.node(unreal.MaterialExpressionTextureObject, texture=tex, sampler_type=kind)
            self.link(src, "", n, f"Tex{i}")
        # (a reroute each, so that whoever uses them need not know which output is whose)
        return [self.mask(n, "rgba", f"Texel{i}" if i else "") for i in range(len(textures))]

    def link(self, a, a_out, b, b_in):
        names = [b_in] + {"ScatteringCoefficients": ["Scattering Coefficients"],
                          "AbsorptionCoefficients": ["Absorption Coefficients"],
                          "PhaseG": ["Phase G"], "ColorScaleBehindWater": ["Color Scale Behind Water"],
                          "Alpha": ["Alpha", "Lerp Alpha"]}.get(b_in, [])
        for nm in names:
            try:
                if MEL.connect_material_expressions(a, a_out, b, nm):
                    return True
            except Exception:  # noqa: BLE001
                pass
        self.broken.append(f"could not connect -> {type(b).__name__}.{b_in}")
        C.warn(f"{self.name}: could not connect -> {type(b).__name__}.{b_in}")
        return False

    def op(self, cls, a, b, a_out="", b_out=""):
        n = self.node(cls)
        self.link(a, a_out, n, "A")
        self.link(b, b_out, n, "B")
        return n

    def mul(self, a, b, a_out="", b_out=""):
        return self.op(unreal.MaterialExpressionMultiply, a, b, a_out, b_out)

    def add(self, a, b, a_out="", b_out=""):
        return self.op(unreal.MaterialExpressionAdd, a, b, a_out, b_out)

    def sub(self, a, b, a_out="", b_out=""):
        return self.op(unreal.MaterialExpressionSubtract, a, b, a_out, b_out)

    def lerp(self, a, b, alpha, a_out="", b_out="", alpha_out=""):
        n = self.node(unreal.MaterialExpressionLinearInterpolate)
        self.link(a, a_out, n, "A")
        self.link(b, b_out, n, "B")
        self.link(alpha, alpha_out, n, "Alpha")
        return n

    def one_input(self, cls, src, src_out="", **props):
        n = self.node(cls, **props)
        self.link(src, src_out, n, "")
        return n

    # ---- small maths shortcuts (the water graphs are mostly arithmetic)
    def div(self, a, b, a_out="", b_out=""):
        return self.op(unreal.MaterialExpressionDivide, a, b, a_out, b_out)

    def maxn(self, a, b, a_out="", b_out=""):
        return self.op(unreal.MaterialExpressionMax, a, b, a_out, b_out)

    def dot(self, a, b, a_out="", b_out=""):
        return self.op(unreal.MaterialExpressionDotProduct, a, b, a_out, b_out)

    def sat(self, src, src_out=""):
        return self.one_input(unreal.MaterialExpressionSaturate, src, src_out)

    def one_minus(self, src, src_out=""):
        return self.one_input(unreal.MaterialExpressionOneMinus, src, src_out)

    def sin(self, cycles, src_out=""):
        """sin(2 pi x): the Sine node's period is 1 (set explicitly), so its input is in cycles, not radians."""
        return self.one_input(unreal.MaterialExpressionSine, cycles, src_out, period=1.0)

    def cos(self, cycles, src_out=""):
        """cos(2 pi x) - see sin()."""
        return self.one_input(unreal.MaterialExpressionCosine, cycles, src_out, period=1.0)

    def mask(self, src, channels, src_out=""):
        """Component mask, channels = any of "rgba" (e.g. "rg")."""
        return self.one_input(unreal.MaterialExpressionComponentMask, src, src_out, r="r" in channels,
                              g="g" in channels, b="b" in channels, a="a" in channels)

    def append(self, a, b):
        n = self.node(unreal.MaterialExpressionAppendVector)
        self.link(a, "", n, "A")
        self.link(b, "", n, "B")
        return n

    def out(self, node, prop, node_out=""):
        try:
            MEL.connect_material_property(node, node_out, prop)
        except Exception as e:  # noqa: BLE001
            C.warn(f"{self.name}: output {prop}: {e}")

    def settings(self, **props):
        for k, v in props.items():
            try:
                self.mat.set_editor_property(k, v)
            except Exception as e:  # noqa: BLE001
                C.warn(f"{self.name}: setting {k}: {e}")

    def sqrt(self, src, src_out=""):
        return self.one_input(unreal.MaterialExpressionSquareRoot, src, src_out)

    def finish(self, trial=False):
        """Compiles and saves. trial: says nothing if that fails (_built_with_branches asks and builds it again)."""
        # skeletal: only the masters the student's slots derive from (PBR body, opaque/emissive duel disk) -
        # every other master would just compile unused GPU-skin permutations
        flags = ["used_with_instanced_static_meshes", "used_with_nanite"]
        if self.name in SKELETAL_MASTERS:
            flags.append("used_with_skeletal_mesh")
        for flag in flags:
            try:
                self.mat.set_editor_property(flag, True)
            except Exception:  # noqa: BLE001
                pass
        MEL.layout_material_expressions(self.mat)
        report = [str(e) for e in MEL.recompile_material(self.mat) or []]
        if VERIFY_COMPILE and not trial:
            report += _compile_report(self.mat)
        self.report = report
        if report and not trial:
            COMPILE_ERRORS[self.name] = report
            C.error(f"{self.name} does not compile: " + "; ".join(report))
        unreal.EditorAssetLibrary.save_loaded_asset(self.mat)
        return self.mat


# Master material -> what the shader compiler said about it, for the scripts that must fail when a material does.
COMPILE_ERRORS = {}
# Wait for the shaders of every master and read their statistics (rebuild_water_cli.py): the translator's errors come
# back from recompile_material at once, the shader compiler's only when it is done.
VERIFY_COMPILE = False


def _compile_report(mat):
    """Compiles `mat` to the end; logs its cost and returns the problems found."""
    try:
        st = MEL.get_statistics(mat)
        ps, vs, samplers = (int(st.get_editor_property(k)) for k in (
            "num_pixel_shader_instructions", "num_vertex_shader_instructions", "num_samplers"))
        fetches = int(st.get_editor_property("num_pixel_texture_samples"))
    except Exception as e:  # noqa: BLE001
        return [f"no shader statistics: {e}"]
    C.log(f"{mat.get_name()}: {ps} pixel / {vs} vertex instructions, {fetches} texture samples, {samplers} samplers")
    return [] if ps > 0 else ["the shaders did not compile (no pixel shader instructions)"]


def branch_code(normals, clamp=False):
    """The shader code of Graph.reads for that many textures; normals: which of them are normal maps."""
    sampler = f"View.MaterialTextureBilinear{'Clamped' if clamp else 'Wraped'}Sampler"              # (spelt so by the engine)
    lines = ["MaterialFloat4 Texel0 = 0;", *(f"Texel{i} = 0;" for i in range(1, len(normals))), "[branch]", "if (When > 0.0)", "{"]
    # (what the editor's own samples do for temporal upscaling: a sharper mip than the pixel asks for)
    size = ", ".join(f"{d} * View.MaterialTextureDerivativeMultiply" for d in ("UvDx", "UvDy"))
    for i, normal in enumerate(normals):
        # (the editor's shared sampler: a shader has 16, and every texture object comes with its own)
        read = f"Texture2DSampleGrad(Tex{i}, {sampler}, Uv, {size})"
        lines.append(f"    Texel{i} = {f'UnpackNormalMap({read})' if normal else read};")
    return "\n".join([*lines, "}", "return Texel0;"])


def _built_with_branches(name, draw):
    """Master `name`, drawn by draw(Graph), with the reads that are not needed skipped (Graph.reads). Shader code of our
    own is what an engine update may break, and a master that does not compile is a grey checkerboard all over the
    island: so its shaders are waited for, and if anything is wrong with them it is built again from plain nodes."""
    g = Graph(name)
    g.branching = True
    draw(g)
    mat = g.finish(trial=True)
    wrong = g.broken or g.report or _compile_report(mat)
    if not wrong:
        return mat
    C.log(f"{name}: no branches on this engine, every texture is read everywhere ({'; '.join(wrong)})")
    g = Graph(name)
    draw(g)
    return g.finish()


SKELETAL_MASTERS = {"M_DA_PBR", "M_DA_PBRFoliage", "M_DA_Master", "M_DA_Emissive"}


def T(name):
    return C.load(f"{C.TEX_DIR}/{name}")


S_LIN = unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR
S_NRM = unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL
S_MSK = unreal.MaterialSamplerType.SAMPLERTYPE_MASKS
S_COL = unreal.MaterialSamplerType.SAMPLERTYPE_COLOR


# --------------------------------------------------------------------------- MPC
MPC_SCALARS = (("NightFactor", 0.0), ("TimeOfDay", 16.0))
MPC_VECTORS = (("SunDirection", (0.3, 0.2, 0.93, 1.0)),)       # towards the sun (ADAIslandManager)


def _has_parameters(mpc):
    """Whether the collection already holds exactly MPC_SCALARS and MPC_VECTORS."""
    try:
        have = [[str(q.get_editor_property("parameter_name")) for q in mpc.get_editor_property(k)]
                for k in ("scalar_parameters", "vector_parameters")]
    except Exception:  # noqa: BLE001 - then it is written afresh
        return False
    return have == [[n for n, _ in MPC_SCALARS], [n for n, _ in MPC_VECTORS]]


def build_mpc():
    path = f"{C.MAT_DIR}/MPC_DuelAcademy"
    mpc = C.load(path)
    if mpc is None:
        mpc = C.asset_tools().create_asset("MPC_DuelAcademy", C.MAT_DIR, unreal.MaterialParameterCollection,
                                          unreal.MaterialParameterCollectionFactoryNew())
    elif _has_parameters(mpc):
        # Every parameter gets a new id when it is written, and a material finds its parameter by that id: writing
        # the same collection again breaks each material on disk that is not rebuilt in the same run ("Collection-
        # Parameter has invalid parameter").
        return mpc
    params = []
    for n, v in MPC_SCALARS:
        p = unreal.CollectionScalarParameter()
        p.set_editor_property("parameter_name", n)
        p.set_editor_property("default_value", v)
        params.append(p)
    mpc.set_editor_property("scalar_parameters", params)
    vparams = []
    for n, v in MPC_VECTORS:
        p = unreal.CollectionVectorParameter()
        p.set_editor_property("parameter_name", n)
        p.set_editor_property("default_value", unreal.LinearColor(*v))
        vparams.append(p)
    try:
        mpc.set_editor_property("vector_parameters", vparams)
    except Exception as e:  # noqa: BLE001
        C.warn(f"MPC vector parameters: {e}")
    unreal.EditorAssetLibrary.save_loaded_asset(mpc)
    return mpc


def night_factor(g, mpc):
    return g.node(unreal.MaterialExpressionCollectionParameter, collection=mpc, parameter_name="NightFactor")


# --------------------------------------------------------------------------- masters
def build_master():
    g = Graph("M_DA_Master")
    uv = g.node(unreal.MaterialExpressionTextureCoordinate)
    tiling = g.scalar("Tiling", 1.0)
    uvt = g.mul(uv, tiling)
    tint = g.vector("Tint", (1, 1, 1))
    det = g.tex("DetailTex", T("T_Grunge_D"), S_LIN, uvt)
    det2 = g.mul(det, g.const(2.0), "R")
    # Farther than 15 m the grain loses most of its contrast up to 75 m: there its repetition shows, not the grain. (All
    # detail textures are 0.5 on average, so the colour stays.)
    far = g.sat(g.div(g.sub(g.node(unreal.MaterialExpressionPixelDepth), g.const(1500.0)), g.const(6000.0)))
    strength = g.mul(g.scalar("DetailStrength", 1.0), g.sub(g.const(1.0), g.mul(far, g.const(0.65))))
    detail = g.lerp(g.const(1.0), det2, strength)
    # Weather: blotches of 9 m and of 2 m, and streaks down the walls, laid over the whole building, so that a wall is not
    # one even colour and its tile not seen to repeat. Measured from the object, or it would swim over whatever moves.
    at = g.sub(g.node(unreal.MaterialExpressionWorldPosition), g.node(unreal.MaterialExpressionObjectPositionWS))
    lies = g.sat(g.mul(g.sub(g.one_input(unreal.MaterialExpressionAbs, g.mask(g.node(unreal.MaterialExpressionVertexNormalWS), "b")),
                             g.const(0.6)), g.const(8.0)))
    wall = g.append(g.dot(at, g.const3((0.8, 0.6, 0.0))), g.mul(g.mask(at, "b"), g.const(0.35)))
    face = g.lerp(wall, g.mask(at, "rg"), lies)
    blotch = g.tex("WeatherTex", T("T_Grunge_D"), S_LIN, g.mul(face, g.const(1.0 / 2900.0)))
    spot = g.tex("WeatherTex2", T("T_Grunge_D"), S_LIN, g.mul(face, g.const(1.0 / 610.0)))
    weather = g.add(g.mul(blotch, g.const(0.65), "R"), g.mul(spot, g.const(0.35), "R"))             # 0.5 on average
    weather = g.sat(g.add(g.mul(g.sub(weather, g.const(0.5)), g.const(2.0)), g.const(0.5)))
    strong = g.scalar("Weather", 0.0)
    dirt = g.lerp(g.const3((0.80, 0.78, 0.73)), g.const3((1.16, 1.17, 1.19)), weather)               # dirt is warm, clean is not
    base = g.mul(g.mul(tint, detail), g.lerp(g.const3((1.0, 1.0, 1.0)), dirt, strong))
    g.out(base, unreal.MaterialProperty.MP_BASE_COLOR)
    rough = g.add(g.scalar("Roughness", 0.8), g.mul(g.mul(g.sub(g.const(0.5), weather), g.const(0.30)), strong))
    g.out(g.sat(rough), unreal.MaterialProperty.MP_ROUGHNESS)
    g.out(g.scalar("Metallic", 0.0), unreal.MaterialProperty.MP_METALLIC)
    nrm = g.tex("DetailNormal", T("T_Plaster_N"), S_NRM, uvt)
    flat = g.const3((0, 0, 1))
    n = g.lerp(flat, nrm, g.scalar("NormalStrength", 0.0), "", "RGB")
    g.out(n, unreal.MaterialProperty.MP_NORMAL)
    return g.finish()


def _plant(g, color, out=""):
    """What all leaves have in common: they sway, light shines through them, no two plants are the same green, and what is
    near the ground or deep in the crown is darker. color: of the leaf itself. The numbers of a kind of plant are in
    draw_rules.PLANTS (_set_plant)."""
    g.settings(two_sided=True, shading_model=unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE,
               max_world_position_offset_displacement=draw_rules.MOST_SWAY)
    # ---- (vertices) each plant round its own foot. ObjectPositionWS is that of the instance here, and only here.
    wp, foot = g.node(unreal.MaterialExpressionWorldPosition), g.node(unreal.MaterialExpressionObjectPositionWS)
    t = g.node(unreal.MaterialExpressionTime)
    over = g.mask(g.sub(wp, foot), "b")
    high = g.sat(g.div(over, g.scalar("PlantHeight", 700.0)))
    along = g.dot(wp, g.const3((0.83, 0.56, 0.0)))
    # gusts some 60 m apart roll over the island; in them everything sways in its own time, and the leaves flutter
    gust = g.add(g.const(0.62), g.mul(g.sin(g.sub(g.mul(along, g.const(1.0 / 6100.0)), g.mul(t, g.const(0.11)))), g.const(0.38)))
    speed = g.scalar("WindSpeed", 0.3)
    sway = g.sin(g.add(g.mul(t, speed), g.mul(along, g.const(1.0 / 1900.0))))
    flutter = g.sin(g.add(g.mul(g.mul(t, speed), g.const(3.7)), g.mul(g.add(g.dot(wp, g.const3((1.0, 1.0, 1.0))), over), g.const(1.0 / 230.0))))
    lean = g.add(g.add(g.const(0.35), g.mul(sway, g.const(0.65))), g.mul(flutter, g.const(0.22)))
    # still from "WindReach" on, where the engine stops asking (world_position_offset_disable_distance): nothing jumps
    way = g.sub(g.node(unreal.MaterialExpressionCameraPositionWS), foot)
    near = g.sat(g.mul(g.sub(g.const(1.0), g.div(g.sqrt(g.dot(way, way)), g.scalar("WindReach", 5000.0))), g.const(3.0)))
    amount = g.mul(g.mul(g.mul(lean, gust), g.scalar("WindAmount", 5.0)), g.mul(g.mul(high, high), near))
    g.out(g.mul(amount, g.const3((0.83, 0.56, 0.0))), unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)
    # ---- (pixels) a warm, dry green, or a cool, deep one: by plant, and by the stretch of land it grows on
    luck = g.node(unreal.MaterialExpressionPerInstanceRandom)
    at = g.node(unreal.MaterialExpressionWorldPosition)
    land = g.mul(g.sin(g.mul(g.mask(at, "r"), g.const(1.0 / 9700.0))), g.sin(g.mul(g.mask(at, "g"), g.const(1.0 / 7300.0))))
    kind = g.sat(g.add(g.add(g.mul(luck, g.const(0.7)), g.const(0.15)), g.mul(land, g.const(0.22))))
    hue = g.lerp(g.const3((0.80, 0.93, 0.98)), g.const3((1.26, 1.08, 0.72)), kind)
    hue = g.lerp(g.const3((1.0, 1.0, 1.0)), hue, g.scalar("Variation", 0.0))
    up = g.one_input(unreal.MaterialExpressionVertexInterpolator, high)
    light = g.lerp(g.scalar("RootShade", 1.0), g.const(1.06), up)
    leaf = g.mul(color, g.mul(hue, light), out)
    g.out(leaf, unreal.MaterialProperty.MP_BASE_COLOR)
    # what comes through a leaf is yellower than what it throws back
    g.out(g.mul(g.mul(leaf, g.const3((1.0, 1.05, 0.45))), g.scalar("Translucency", 0.0)), unreal.MaterialProperty.MP_SUBSURFACE_COLOR)
    g.out(g.const(0.25), unreal.MaterialProperty.MP_SPECULAR)


def _set_plant(mi, name):
    for param, value in draw_rules.plant(name).items():
        MEL.set_material_instance_scalar_parameter_value(mi, param, float(value))


def build_foliage():
    g = Graph("M_DA_Foliage")
    _plant(g, g.vector("Tint", (0.2, 0.5, 0.15)))
    g.out(g.scalar("Roughness", 0.85), unreal.MaterialProperty.MP_ROUGHNESS)
    return g.finish()


def build_glass():
    g = Graph("M_DA_Glass")
    g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, two_sided=True)
    try:
        g.settings(translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    except Exception:  # noqa: BLE001
        pass
    g.out(g.vector("Tint", (0.6, 0.75, 0.85)), unreal.MaterialProperty.MP_BASE_COLOR)
    g.out(g.scalar("Roughness", 0.02), unreal.MaterialProperty.MP_ROUGHNESS)
    g.out(g.const(1.0), unreal.MaterialProperty.MP_SPECULAR)
    fres = g.node(unreal.MaterialExpressionFresnel, exponent=3.0)
    op = g.lerp(g.scalar("Opacity", 0.25), g.const(0.85), fres)
    g.out(op, unreal.MaterialProperty.MP_OPACITY)
    return g.finish()


def build_emissive(mpc):
    g = Graph("M_DA_Emissive")
    g.settings(two_sided=True)
    color = g.vector("Tint", (1, 0.85, 0.55))
    tex = g.tex("EmissiveTex", T("T_White") or T("T_Plaster_D"), S_COL,
                g.node(unreal.MaterialExpressionTextureCoordinate))
    use_tex = g.scalar("UseTexture", 0.0)
    texmix = g.lerp(g.const3((1, 1, 1)), tex, use_tex, "", "RGB")
    strength = g.scalar("Strength", 10.0)
    night = night_factor(g, mpc)
    boost = g.lerp(g.const(1.0), g.lerp(g.const(0.12), g.const(1.0), night), g.scalar("NightOnly", 0.0))
    em = g.mul(g.mul(g.mul(color, texmix), strength), boost)
    g.out(em, unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    g.out(g.mul(color, texmix), unreal.MaterialProperty.MP_BASE_COLOR)
    g.out(g.const(0.4), unreal.MaterialProperty.MP_ROUGHNESS)
    return g.finish()


# --------------------------------------------------------------------------- water (ocean, lake, pools, rivers)
# Number of Gerstner slots of M_DA_Water = DAWater::MaxWaves (Source/.../Public/DAWaterWaves.h).
WAVE_SLOTS = 12
# The first slots (the steepest waves of the set, Tools/dai/water.py TRAIL_WAVES) are also asked where they crested
# this many seconds ago: that is where foam still lies.
TRAIL_SLOTS = 6
TRAIL_AGES = (0.8, 2.0)
# The island-wide maps (T_WaveMask, T_WaterShore) cover the terrain domain, centred on the world origin (cm).
ISLAND_MIN_CM = -153600.0
ISLAND_SIZE_CM = 307200.0
# The sea flattens between these distances (cm, max(|x|, |y|)) = DAWater::DefaultFadeStart / DefaultFadeEnd:
# SM_Ocean's fine grid ends at +-1.8 km, the coarse rings beyond stay flat (no cracks, no aliasing).
WAVE_FADE_START = 160000.0
WAVE_FADE_END = 178000.0
TWO_PI = 6.283185307179586
# The mask also dies away over the last metres of the terrain domain (Tools/dai/water.py EDGE_FADE_M), because the
# coarse mesh beyond cannot carry waves. The shading can: between these distances the waves come back in the normal
# and the whitecaps, while the surface itself stays flat.
FAR_SEA_START = 130400.0
FAR_SEA_END = 152400.0
# Ripple tiles (Tools/dai/water.py RIPPLE_BANDS): texture, tile (cm), the wavelength in the middle of its band (cm).
RIPPLE_TILES = (("L", "T_WaterRippleL_N", 4000.0, 519.6), ("M", "T_WaterRippleM_N", 1300.0, 164.3),
                ("S", "T_WaterRippleS_N", 350.0, 36.74), ("XL", "T_WaterRippleL_N", 12000.0, 1558.8))
# (XL = the L tile laid three times as large: the chop of 9 - 27 m, for which the sea's mesh is too coarse)
RIPPLE_SLOPE = 0.25               # rms slope stored in the tiles
RIPPLE_SECOND = 0.83              # each tile is laid twice; the second copy is this much smaller
# scattering / absorption are 1/cm in the engine, 1/m in the palette
PER_METRE = 0.01
WATER_IOR2 = 1.777                # refractive index of water, squared
REFRACTION_REF_CM = 800.0         # depth at T_WaterShore.R = 1 (SHORE_DEPTH_M)
SHORE_GROUND_M = 1.25             # T_WaterShore.B: 0 / 1 = the ground this far above / below the water (GROUND_M)


def TX(*names):
    """First of the named textures that exists (None if none does) - new textures fall back to older ones
    so the materials still build against a SourceAssets folder from before the water upgrade."""
    for name in names:
        tex = T(name)
        if tex is not None:
            return tex
    return None


def _sample_level0(node):
    """Sample mip 0 explicitly: this lookup also runs in the vertex shader (world position offset)."""
    try:
        node.set_editor_property("mip_value_mode", unreal.TextureMipValueMode.TMVM_MIP_LEVEL)
        node.set_editor_property("const_mip_value", 0)
    except Exception:  # noqa: BLE001 - the translator samples level 0 outside the pixel shader anyway
        pass
    return node


def _use_slw(g):
    """Makes the material single layer water; False when the editor has no such thing (the caller falls back).
    The output node comes first and with one pin wired: without it, every step of building the graph logs a compile
    failure, and a real one would drown among hundreds of them."""
    try:
        g.slw = g.node(unreal.MaterialExpressionSingleLayerWaterMaterialOutput)
        g.link(g.scalar("PhaseG", 0.2), "", g.slw, "PhaseG")
        g.mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_SINGLE_LAYER_WATER)
    except Exception:  # noqa: BLE001
        g.slw = None
        return False
    # The ripples move without motion vectors, which the temporal upscaler has to know or it smears them.
    g.settings(has_pixel_animation=True)
    # (the wet of M_DA_WetStone lies on the stone under the water, not on the water)
    g.settings(material_decal_response=unreal.MaterialDecalResponse.MDR_NONE)
    try:
        # the bed is shifted by the difference between the rippled and the flat surface
        g.mat.set_editor_property("refraction_method", unreal.RefractionMode.RM_PIXEL_NORMAL_OFFSET)
    except Exception as e:  # noqa: BLE001 - the water works without; the bed just does not swim
        C.warn(f"{g.name}: no refraction: {e}")
    return True


# Wind ripples a span or two long run at some 75 cm a second; crossing trains cannot all be followed, their mean can.
RIPPLE_RUN_CM = 75.0


def _ripple_run(g, look, foam, depth01=None):
    """The way (cm, world) from a piece of the open water's pattern to where it was a second ago: ripples run with the
    wind, foam stays, and so does the bed that shows through the shallows (told to run, the light net on it was wiped
    into scratches). depth01: R of T_WaterShore, 1 at 8 m."""
    wind = g.mul(g.add(look.ripple("RippleLA")[0], look.ripple("RippleLB")[0]), g.const(0.5))
    back = g.mul(g.mul(look("WaveSpeed"), g.const(-RIPPLE_RUN_CM)), g.one_minus(g.sat(g.mul(foam, g.const(3.0)))))
    if depth01 is not None:
        back = g.mul(back, g.sat(g.mul(g.sub(depth01, g.const(0.25)), g.const(2.5))))         # from 2 m down, all at 5 m
    return g.append(g.mul(wind, back), g.const(0.0))


def _temporal(g, before=None):
    """What the temporal upscaler has to know about the surface, or it wipes foam and ripples into brush strokes and
    glitter into haze (both need the r.Velocity.*.Supported settings of DefaultEngine.ini).
    before: the way (cm, world) to where this piece of water was a second ago. Responsive: 0 keeps the picture's
    history, up to 0.5 distrusts it, above that it is thrown away."""
    try:
        if before is not None:
            g.link(g.mul(before, g.node(unreal.MaterialExpressionDeltaTime)), "",
                   g.node(unreal.MaterialExpressionMotionVectorWorldOffsetOutput), "")
        g.link(g.scalar("Responsive", 0.5), "", g.node(unreal.MaterialExpressionTemporalResponsivenessOutput), "")
    except Exception as e:  # noqa: BLE001 - an engine without them shows softer water
        C.warn(f"{g.name}: the upscaler is not told how the water moves: {e}")


def _slw_output(g, scatter, absorb, behind=None):
    """What the body of water does to light (1/cm). behind: optional colour factor on what is seen through it."""
    g.link(scatter, "", g.slw, "ScatteringCoefficients")
    g.link(absorb, "", g.slw, "AbsorptionCoefficients")
    if behind is not None:
        g.link(behind, "", g.slw, "ColorScaleBehindWater")


def _foam_texture():
    """(texture, blob channel, lace channel): T_WaterFoam (R = thick blobs, G = lacy network), else the foam
    channel of T_WaterStreaks (G), else plain noise."""
    tex = T("T_WaterFoam")
    if tex is not None:
        return tex, "R", "G"
    tex = T("T_WaterStreaks")
    if tex is not None:
        return tex, "G", "G"
    return T("T_Noise"), "R", "R"


def _detail_normals(g, xy, t, layers):
    """Sum of panned normal-map layers (tangent xy). layers = [(texture, uv scale, pan x, pan y, weight node
    or None)]; returns a float2 node."""
    total = None
    for tex, scale, sx, sy, weight in layers:
        pan = g.node(unreal.MaterialExpressionPanner, speed_x=sx, speed_y=sy)
        g.link(g.mul(xy, g.const(scale)) if scale != 1.0 else xy, "", pan, "Coordinate")
        g.link(t, "", pan, "Time")
        n = g.mask(g.tex("", tex, S_NRM, pan, param=False), "rg", "RGB")
        if weight is not None:
            n = g.mul(n, weight)
        total = n if total is None else g.add(total, n)
    return total


# Look of the open water: palette key, parameter, default. M_DA_River takes the values of the lake and of the sea
# too (Lake<parameter> / Sea<parameter>) and turns into either where it runs into it.
OPEN_LOOK = (
    ("wave_strength", "WaveStrength", 1.0),         # scales all ripples (their slopes: `ripples`)
    ("wave_speed", "WaveSpeed", 1.0),               # scales the speed of the ripples; 1 = real
    ("rough_near", "RoughNear", 0.065),             # roughness where every ripple is visible
    ("rough_max", "RoughMax", 0.36),                # ... and at most, with everything lost in the distance
    ("reflect_lift", "ReflectLift", 0.05),          # lowest reflection, as the height of its unit vector
    ("specular", "Specular", 0.255),                # 0.255 = water (F0 0.02), 0.5 = glass
    ("path_fix", "PathCorrection", 1.0),            # 1 = light bends into the water (see _path_scale)
    ("refraction", "RefractionScale", 0.07),
    ("refraction_max", "RefractionMax", 0.06),
    ("shallow_scatter", "ShallowScatter", 1.6),     # factors on scatter / absorb at the waterline, 1 at 8 m depth
    ("shallow_absorb", "ShallowAbsorption", 0.6),
    ("foam", "ShoreFoam", 0.0),
    ("foam_size", "FoamSize", 6.0),                 # metres one tile of the foam covers
    ("foam_sharp", "FoamSharp", 2.4),               # edge of the foam: 1 soft .. 5 cut out
    ("foam_rough", "FoamRough", 0.6),
    ("foam_opacity", "FoamOpacity", 0.88),
    ("shore_rim", "ShoreRim", 0.045),               # width of the foam at the waterline, in 40 m
    ("shore_reach", "ShoreReach", 0.4),             # how far out the bands of wash begin, in 40 m
    ("shore_bands", "ShoreBands", 5.0),             # number of them over 40 m
    ("shore_speed", "ShoreSpeed", 0.12),            # washes per second
    ("shore_wobble", "ShoreWobble", 0.9),           # how unevenly they arrive along the shore, in washes
    ("pixel_angle", "PixelAngle", 0.001),           # what a pixel covers at a distance of 1 (90 degrees, 1920 px)
)
FOAM_COLOR = (0.9, 0.95, 1.0)                    # palette key foam_color
RIPPLE_DEFAULTS = {"L": 0.075, "M": 0.078, "S": 0.095, "Micro": 0.11, "XL": 0.0}      # rms slopes, wind of 6 - 7 m/s
RIPPLE_VECTORS = tuple(f"Ripple{band}{copy}" for band, *_ in RIPPLE_TILES for copy in "AB")


def ripple_vectors(heading=100.0, fan=20.0, size=1.0, mirror_y=False):
    """Ripple<L|M|S><A|B> parameters: (direction x, y, 1 / tile, tiles per second) of the two copies of each ripple
    tile. heading: where the wind blows to, degrees counter-clockwise from east (the palette's axes; Unreal's Y points
    south); the copies travel `fan` degrees either side of it at the deep-water speed of the waves they carry."""
    out = {}
    for band, _tex, tile, length in RIPPLE_TILES:
        for copy, side, k in (("A", 1.0, size), ("B", -1.0, size * RIPPLE_SECOND)):
            a = math.radians(heading + side * fan)
            speed = (981.0 * length * k / TWO_PI) ** 0.5
            out[f"Ripple{band}{copy}"] = (math.cos(a), math.sin(a) * (1.0 if mirror_y else -1.0), 1.0 / (tile * k),
                                          speed / (tile * k))
    return out


class _Look:
    """The open water's parameters inside a graph: plain ones in M_DA_Water; in M_DA_River the lake's and the sea's,
    chosen by sea_side (0 lake .. 1 sea)."""

    def __init__(self, g, sea_side=None):
        self.g, self.sea_side, self.nodes = g, sea_side, {}
        self.defaults = {param: value for _key, param, value in OPEN_LOOK}
        self.defaults.update({f"Ripple{k}": v for k, v in RIPPLE_DEFAULTS.items()})
        self.defaults.update(ripple_vectors())
        for name in self.defaults:          # also what this graph has no use for: instances set all of them
            self(name)

    def __call__(self, name):
        if name not in self.nodes:
            v = self.defaults[name]

            def param(prefix):
                return self.g.vector(prefix + name, v[:3], v[3]) if isinstance(v, tuple) \
                    else self.g.scalar(prefix + name, v)

            if self.sea_side is None:
                self.nodes[name] = param("")
            elif isinstance(v, tuple):
                lake, sea = param("Lake"), param("Sea")
                self.nodes[name] = self.g.lerp(lake, sea, self.sea_side), \
                    self.g.lerp(lake, sea, self.sea_side, "A", "A")
            else:
                self.nodes[name] = self.g.lerp(param("Lake"), param("Sea"), self.sea_side)
        return self.nodes[name]

    def ripple(self, name):
        """(direction float2, 1 / tile, tiles per second) of a ripple vector."""
        node = self(name)
        rgb, a, a_out = (node[0], node[1], "") if isinstance(node, tuple) else (node, node, "A")
        return self.g.mask(rgb, "rg"), self.g.mask(rgb, "b"), (a, a_out)


def _view_z(g):
    """How steeply the camera looks down on level water: 1 straight down .. 0 (kept above 0.02) along it."""
    return g.maxn(g.mask(g.node(unreal.MaterialExpressionCameraVectorWS), "b"), g.const(0.02))


def _footprints(g, look):
    """What a pixel covers of the water (cm): (along the view, where the surface is foreshortened, and on average)."""
    depth = g.node(unreal.MaterialExpressionPixelDepth)
    vz = _view_z(g)
    size = g.mul(depth, look("PixelAngle"))
    return g.div(size, vz), g.div(size, g.sqrt(vz)), depth


def _visible(g, footprint, inv_length):
    """Weight of a wave: 1 while a pixel covers less than a quarter of it, 0 from half of it on."""
    return g.sat(g.sub(g.const(2.0), g.mul(g.mul(footprint, inv_length), g.const(4.0))))


def _lost(g, w):
    """The share of a wave's slope variance its weight w takes away."""
    return g.one_minus(g.mul(w, w))


def _open_water_ripples(g, look, xy, time, footprint, when=None):
    """Wind ripples of the sea and the lake: (normal xy, mean-square slope of the ripples that are not in it).

    Three tiles of narrow wave bands and the longest once more, enlarged; each laid twice, `fan` degrees either side of the wind, and each moving along
    its own direction at the speed of its waves, so the pattern never slides as a whole and never repeats in step.
    A band fades out before the pixels get too coarse for it; its slope goes into the roughness instead.
    when: 0 where none of this shows (Graph.reads)."""
    def drawn(weight):
        return weight if when is None else g.mul(weight, when)
    t = g.mul(time, look("WaveSpeed"))
    strength = look("WaveStrength")
    total = lost = None
    for band, tex, _tile, length in RIPPLE_TILES:
        amount = look(f"Ripple{band}")
        w = _visible(g, footprint, g.const(1.0 / length))
        both = None
        for copy in "AB":
            d, inv_tile, (rate, rate_out) = look.ripple(f"Ripple{band}{copy}")
            across = g.append(g.mul(g.mask(d, "g"), g.const(-1.0)), g.mask(d, "r"))
            u = g.sub(g.mul(g.dot(d, xy), inv_tile), g.mul(t, rate, "", rate_out))
            v = g.mul(g.dot(across, xy), inv_tile)
            uv = g.append(u, v) if copy == "A" else g.append(g.add(u, g.const(0.37)), g.add(v, g.const(0.61)))
            n, = g.reads(drawn(g.mul(amount, w)), uv, [("", TX(tex, "T_WaterNormal"), S_NRM)])
            tilt = g.div(g.mask(n, "rg"), g.maxn(g.mask(n, "b"), g.const(0.2)))
            world = g.add(g.mul(d, g.mask(tilt, "r")), g.mul(across, g.mask(tilt, "g")))
            both = world if both is None else g.add(both, world)
        part = g.mul(both, g.mul(g.mul(amount, w), g.const(1.0 / (RIPPLE_SLOPE * 2.0 ** 0.5))))
        gone = g.mul(g.mul(amount, amount), _lost(g, w))
        total = part if total is None else g.add(total, part)
        lost = gone if lost is None else g.add(lost, gone)
    # What no tile holds (under 15 cm): half of it is drawn close by, with the S tile laid a fifth as large - it breaks
    # the sun's glitter into points, without it the glitter lay on the waves in blots; the rest blurs from some 40 m on.
    micro = look("RippleMicro")
    w = _visible(g, footprint, g.const(1.0 / 7.3))
    d, inv_tile, (rate, rate_out) = look.ripple("RippleSB")
    across = g.append(g.mul(g.mask(d, "g"), g.const(-1.0)), g.mask(d, "r"))
    uv = g.append(g.sub(g.mul(g.mul(g.dot(d, xy), inv_tile), g.const(5.0)), g.mul(g.mul(t, rate, "", rate_out), g.const(2.24))),
                  g.mul(g.mul(g.dot(across, xy), inv_tile), g.const(5.0)))
    n = g.mask(g.reads(drawn(g.mul(micro, w)), uv, [("", TX("T_WaterRippleS_N", "T_WaterNormal"), S_NRM)])[0], "rg")
    fine = g.add(g.mul(d, g.mask(n, "r")), g.mul(across, g.mask(n, "g")))
    total = g.add(total, g.mul(fine, g.mul(g.mul(micro, w), g.const(0.7 / RIPPLE_SLOPE))))
    lost = g.add(lost, g.mul(g.mul(micro, micro), g.maxn(g.sat(g.mul(footprint, g.const(1.0 / 10.0))),
                                                         g.mul(_lost(g, w), g.const(0.5)))))
    return g.mul(total, strength), g.mul(lost, g.mul(strength, strength))


def _open_water_rough(g, look, lost):
    """Roughness from the mean-square slope the picture no longer shows: a GGX lobe of alpha^2 = m has the spread of
    a surface with that slope, and alpha = roughness^2. It is why the far sea glitters broadly and is no mirror."""
    near = look("RoughNear")
    near2 = g.mul(near, near)
    return g.op(unreal.MaterialExpressionMin, g.sqrt(g.sqrt(g.add(g.mul(near2, near2), lost))), look("RoughMax"))


def _lift_reflection(g, n, lift):
    """The unit normal n (world), turned where it has to be so that the mirrored view ray leaves the water upwards.
    The steep far side of a wave would send it down, through the surface, and show the sand of the sea bed as bright
    blots. In truth it meets the next wave and is thrown up again by about as much as it was going down: |z|,
    rounded off at 0 by `lift`."""
    v = g.node(unreal.MaterialExpressionCameraVectorWS)
    r = g.sub(g.mul(n, g.mul(g.dot(n, v), g.const(2.0))), v)
    rz = g.mask(r, "b")
    r = g.append(g.mask(r, "rg"), g.sqrt(g.add(g.mul(rz, rz), g.mul(lift, lift))))
    return g.one_input(unreal.MaterialExpressionNormalize,
                       g.add(v, g.one_input(unreal.MaterialExpressionNormalize, r)))


def _facing(g, variance):
    """Normal xy to add so that the surface shows the ripple faces one would see. From low down most of them that lean
    away are hidden behind the ones that lean this way; a flat plane with a normal map shows both alike, reflects the
    white sky at the horizon in half of them, and far or shallow water turns to milk. For slopes spread evenly about
    level (variance along the view s^2) the visible ones lean towards the eye by s^2 tan(view angle), at the horizon
    1.25 s. variance: mean square of the slope, both directions together."""
    v = g.node(unreal.MaterialExpressionCameraVectorWS)
    vz = _view_z(g)
    flat = g.mask(v, "rg")
    along2 = g.mul(variance, g.const(0.5))
    tan = g.div(g.sqrt(g.maxn(g.sub(g.const(1.0), g.mul(vz, vz)), g.const(0.0))), vz)
    lean = g.div(g.mul(along2, tan), g.sqrt(g.add(g.mul(g.mul(along2, g.mul(tan, tan)), g.const(0.64)), g.const(1.0))))
    return g.mul(g.div(flat, g.sqrt(g.add(g.dot(flat, flat), g.const(1e-4)))), lean)


def _ripple_variance(g, look):
    """Mean-square slope of all wind ripples of the open water (OPEN_LOOK), drawn or not."""
    total = None
    for band in [b for b, *_ in RIPPLE_TILES] + ["Micro"]:
        amount = look(f"Ripple{band}")
        part = g.mul(amount, amount)
        total = part if total is None else g.add(total, part)
    strength = look("WaveStrength")
    return g.mul(total, g.mul(strength, strength))


def _seen_drop(g):
    """How far below the surface (cm) that lies which the straight view ray hits behind the water."""
    behind = g.node(unreal.MaterialExpressionSceneDepthWithoutWater)
    above = g.sub(g.mask(g.node(unreal.MaterialExpressionCameraPositionWS), "b"),
                  g.mask(g.node(unreal.MaterialExpressionWorldPosition), "b"))
    return g.mul(g.sub(g.div(behind, g.maxn(g.node(unreal.MaterialExpressionPixelDepth), g.const(1.0))), g.const(1.0)), above)


def _path_scale(g, amount, depth01=None, seen=None):
    """Factor on scatter and absorption. The engine looks through the water along the straight view ray, so from a
    beach, at 10 degrees, half a metre of water counts as three. Light bends into water and never runs flatter than
    41 degrees: this scales the coefficients so that a bed at any depth is dimmed over the bent way (plus the light's
    own way down, which the engine takes as vertical)."""
    vz = _view_z(g)
    bent = g.sqrt(g.one_minus(g.mul(g.one_minus(g.mul(vz, vz)), g.const(1.0 / WATER_IOR2))))
    k = g.div(g.mul(vz, g.add(bent, g.const(1.0))), g.mul(bent, g.add(vz, g.const(1.0))))
    if depth01 is not None and seen is not None:
        # seen: _seen_drop. depth01 (R of T_WaterShore) = the water's own depth here, 1 from 8 m on. Off a beach the straight ray soon runs
        # flatter than the bed falls away: it meets it much deeper or never, and turquoise broke off into navy blue along a
        # ruled line. The bent ray meets it close by, so water never counts for more than it is deep here. Past 5 m the
        # map's end is hidden by letting the depth run on to 38 m. A stone or a boat nearer than the bed changes nothing.
        # Only where one looks flat over the water: the map knows still water, and from above a breaker lost its body.
        on = _smooth01(g, g.sat(g.mul(g.sub(depth01, g.const(0.6)), g.const(2.5))))
        real = g.add(g.add(g.mul(depth01, g.const(800.0)), g.mul(g.mul(on, on), g.const(3000.0))), g.const(5.0))
        cap = g.op(unreal.MaterialExpressionMin, g.div(real, g.maxn(seen, g.const(1.0))), g.const(1.0))
        k = g.mul(k, g.lerp(cap, g.const(1.0), g.sat(g.mul(g.sub(vz, g.const(0.13)), g.const(7.0)))))
    return g.lerp(g.const(1.0), k, amount)


def _refraction(g, look, depth_cm, flat_fade=False):
    """Refraction input: 1 (none) + a shift that grows with the depth of the water and shrinks with the distance; the
    engine's own offset knows neither. flat_fade: none where one looks along the water. It cannot be seen there, and the
    engine then reads the bed at the same pixel as _seen_drop: a pixel apart drew a dark thread where the bed drops away."""
    far = g.maxn(g.node(unreal.MaterialExpressionPixelDepth), g.const(100.0))
    shift = g.div(g.mul(look("RefractionScale"), depth_cm), far)
    if flat_fade:
        shift = g.mul(shift, g.sat(g.mul(g.sub(_view_z(g), g.const(0.14)), g.const(8.0))))
    g.out(g.add(g.op(unreal.MaterialExpressionMin, shift, look("RefractionMax")), g.const(1.0)),
          unreal.MaterialProperty.MP_REFRACTION)


def _open_water_foam(g, look, xy, time, sun, when):
    """(relief, lace, bubbles, light) of the sea's and the lake's drifting foam. sun: the way to the sun; light is then
    how much more or less of it the foam gets for standing up from the water, about 0 +- 0.3 (else None).
    when: 0 where there is no foam (Graph.reads)."""
    foam_tex, blob_ch, lace_ch = _foam_texture()
    blob, threads = blob_ch.lower(), lace_ch.lower()

    def foam_at(uv):
        return g.reads(when, uv, [("", foam_tex, S_LIN)])[0]
    fuv = g.div(xy, g.mul(look("FoamSize"), g.const(100.0)))
    fp1 = g.node(unreal.MaterialExpressionPanner, speed_x=0.012, speed_y=0.007)
    g.link(fuv, "", fp1, "Coordinate")
    g.link(time, "", fp1, "Time")
    fp2 = g.node(unreal.MaterialExpressionPanner, speed_x=-0.009, speed_y=0.011)
    g.link(g.mul(fuv, g.const(1.7)), "", fp2, "Coordinate")
    g.link(time, "", fp2, "Time")
    f1, f2 = foam_at(fp1), foam_at(fp2)
    # Bubbles a hand wide, and among them small ones of 2 cm (the mip-maps take those back with distance). The stronger of
    # the two nets, not their mean: that was an even grey, and thick foam paint.
    small = foam_at(g.mul(fp1, g.const(4.3)))
    bubbles = g.add(g.maxn(g.mask(f1, "b"), g.mul(g.mask(f2, "b"), g.const(0.85))),
                    g.mul(g.sub(g.mask(small, "b"), g.const(0.25)), g.const(0.6)))
    light = None
    if sun is not None:
        # the foam's thickness here less that a hand's breadth nearer to the sun: slopes facing it are bright
        ahead = g.add(fp1, g.mul(g.mask(sun, "rg"), g.div(g.const(0.09), look("FoamSize"))))
        light = g.mul(g.sub(g.mask(f1, blob), g.mask(foam_at(ahead), blob)), g.const(1.6))
        light = g.op(unreal.MaterialExpressionMin, g.maxn(light, g.const(-0.3)), g.const(0.3))
    return (g.add(g.mul(g.mask(f1, blob), g.const(0.6)), g.mul(g.mask(f2, blob), g.const(0.4))),
            g.add(g.mul(g.mask(f1, threads), g.const(0.6)), g.mul(g.mask(f2, threads), g.const(0.4))),
            bubbles, light)


def _sun(g, mpc):
    """The way to the sun (the collection's vector), or None without a collection."""
    return None if mpc is None else g.mask(g.node(unreal.MaterialExpressionCollectionParameter, collection=mpc,
                                                  parameter_name="SunDirection"), "rgb")


def _foam_body(g, foam, bubbles, light=None):
    """(coverage, brightness) of foam 0..1 (_flood): where it is thin it is a film of bubbles with water between them,
    grey against the water; only where it lies thick is it closed and white, and there it has light and shade."""
    grain = g.sat(g.mul(bubbles, g.const(1.9)))
    thick = _smooth01(g, foam)
    cover = g.sat(g.mul(foam, g.lerp(g.add(g.mul(grain, g.const(0.9)), g.const(0.12)), g.add(g.mul(grain, g.const(0.20)), g.const(0.80)), thick)))
    bright = g.mul(g.lerp(g.const(0.70), g.const(0.94), thick), g.lerp(g.const(0.65), g.const(1.08), grain))
    if light is not None:
        bright = g.mul(bright, g.add(g.mul(light, thick), g.const(1.0)))
    return cover, bright


def _flood(g, cover, relief, sharp):
    """Foam on the parts of `relief` (0..1) that stand out of a cover of 0 (none) .. 1 (all of it)."""
    return g.sat(g.mul(g.sub(g.add(cover, relief), g.const(1.0)), sharp))


def _shore_phase(g, xy, time, speed, wobble, when=None):
    """The clock of the wash, in washes, at a place on the shore. The water's foam bands and the run-up on the sand
    (_swash) both read it. wobble: one wash does not reach the whole coast at once. when: see Graph.reads."""
    uneven = g.mask(_patches(g, xy, 32000.0), "g", "RGB") if when is None else g.mask(_patches(g, xy, 32000.0, when), "g")
    return g.add(g.mul(time, speed), g.mul(g.sub(uneven, g.const(0.5)), wobble))


def _run_up(g, clock):
    """How far a wash has come up, 0..1: its foam band meets the waterline at whole numbers of the clock."""
    return g.add(g.mul(g.sin(clock), g.const(0.5)), g.const(0.5))


def _surf_openness(g, iuv):
    """0 in lakes, coves and harbours .. 1 where the sea runs onto an open beach (T_WaveMask.G), or None."""
    tex = T("T_WaveMask")
    return None if tex is None else g.mask(g.tex("", tex, S_MSK, iuv, param=False, clamp=True), "g", "RGB")


def _surf_stand(g, iuv):
    """How high breakers stand here, 0..1 (T_WaveMask.B, dai/water.py surf_map), or None."""
    tex = T("T_WaveMask")
    return None if tex is None else g.mask(g.tex("", tex, S_MSK, iuv, param=False, clamp=True), "b", "RGB")


PATCH_TILE_CM = 16000.0


def _patches(g, xy, tile_cm=PATCH_TILE_CM, when=None):
    """Slow variation: three independent smooth fields, 0..1 in equal shares, that change over about a fifth of the tile
    (T_WaterPatches; T_Noise is no substitute for its looks, it is grain - only for a project without the texture).
    when: read only where it is > 0, and all 0 elsewhere (Graph.reads; the node is then the RGBA itself)."""
    if when is not None:
        return g.reads(when, g.mul(xy, g.const(1.0 / tile_cm)), [("", TX("T_WaterPatches", "T_Noise"), S_LIN)])[0]
    return g.tex("", TX("T_WaterPatches", "T_Noise"), S_LIN, g.mul(xy, g.const(1.0 / tile_cm)), param=False)


SURF_HEIGHT = 0.95            # how high the breakers stand; the sea, the river mouths and the spray must agree on it
SURF_RUN_OUT = 8.0                # breakers shrink over the last 40 m / this before the sand


def _surf_reach(g, look, dist01):
    """Where waves break: all the way from the waterline to about half of ShoreReach, gone at ShoreReach."""
    return g.sat(g.mul(g.one_minus(g.sat(g.div(dist01, look("ShoreReach")))), g.const(1.9)))


def _breaking(g, patches):
    """0..1 along the crest of a breaker: it is strong here and has not broken yet some 30 m on."""
    return g.sat(g.add(g.mul(g.sub(g.mask(patches, "r", "RGB"), g.const(0.5)), g.const(2.2)), g.const(0.70)))


def _surf_relief(g, look, shore_tex, iuv, dist01, clock, openness, mirror, patches, footprint, height):
    """What the breakers add to the normal's xy: a steep face towards the beach, a long back towards the sea. Their
    lines are those of _shore_foam. The way to the shore is the slope of T_WaterShore's distance over two texels.
    Gone where a pixel no longer resolves the face (footprint). -> (xy, how far to shift the foam's pattern in cm: on the
    face as much farther out as it is longer than it looks from above, or its foam is drawn out into strands)."""
    step = 2.0 / 2048.0
    size = _surf_size(g, look, dist01, openness, patches)                        # (nothing of all this without it)
    ahead = [g.mask(g.reads(size, g.add(iuv, g.append(g.const(du), g.const(dv))), [("", shore_tex, S_MSK)], clamp=True)[0], "g")
             for du, dv in ((step, 0.0), (0.0, step))]
    out = g.append(*(g.sub(a, dist01) for a in ahead))
    out = g.mul(out, g.const(40.0 / (step * ISLAND_SIZE_CM / 100.0)))            # metres per metre, 1 = straight out
    out = g.append(g.mask(out, "r"), g.mul(g.mask(out, "g"), g.sub(g.const(1.0), g.mul(mirror, g.const(2.0)))))
    x = g.one_input(unreal.MaterialExpressionFrac, g.add(g.mul(dist01, look("ShoreBands")), clock))

    def hump(middle, half):
        return g.sat(g.one_minus(g.mul(g.one_input(unreal.MaterialExpressionAbs, g.sub(x, g.const(middle))),
                                       g.const(1.0 / half))))
    slope = g.sub(hump(0.94, 0.06), g.mul(hump(0.22, 0.22), g.const(0.27)))      # the two halves add up to 0
    # (the steep face takes an eighth of the way from one breaker to the next)
    fine = _visible(g, footprint, g.mul(look("ShoreBands"), g.const(1.0 / 1000.0)))
    return (g.mul(out, g.mul(g.mul(slope, height), g.mul(g.mul(size, fine), g.const(-1.0)))),
            g.mul(out, g.mul(_surf_height(g, look, x, size, height), g.const(1.5))))


def _surf_size(g, look, dist01, openness, patches):
    """How high a breaker stands, 0..1: it rises where the bottom does, breaks here and not there, and has run out over
    the last metres before the sand."""
    size = g.mul(g.mul(_surf_reach(g, look, dist01), openness), g.lerp(g.const(0.35), g.const(1.0), _breaking(g, patches)))
    return g.mul(size, g.sat(g.mul(dist01, g.const(SURF_RUN_OUT))))


def _surf_lift(g, look, shore_tex, iuv, xy, time, openness, mirror, height):
    """World position offset (cm) of the breakers: the height whose slope _surf_relief puts into the normal, and a crest
    that leans to the beach. Everything is read at mip 0, as this runs in the vertex shader; SM_Ocean is fine enough to
    show it only along open beaches (terrain_mesh.ocean_surface, dai/water.py surf_zone)."""
    out, x, size = _surf_wave(g, look, shore_tex, iuv, xy, time, openness, mirror)
    up = _surf_height(g, look, x, size, height)
    return g.append(g.mul(out, g.mul(up, g.const(-0.55))), up)


def _surf_wave(g, look, shore_tex, iuv, xy, time, stand, mirror):
    """The breakers for a vertex shader (everything at mip 0): the direction out to sea (Unreal's axes), x = how far the
    last crest has run on, in waves (0 on the crest, 0.88 .. 1 on the face before the next), and their size 0..1."""
    def shore(du, dv):
        uv = iuv if not (du or dv) else g.add(iuv, g.append(g.const(du), g.const(dv)))
        return g.mask(_sample_level0(g.tex("", shore_tex, S_MSK, uv, param=False, clamp=True)), "g", "RGB")
    step = 2.0 / 2048.0
    dist01 = shore(0.0, 0.0)
    out = g.append(*(g.sub(shore(*d), dist01) for d in ((step, 0.0), (0.0, step))))
    out = g.mul(out, g.const(40.0 / (step * ISLAND_SIZE_CM / 100.0)))
    out = g.append(g.mask(out, "r"), g.mul(g.mask(out, "g"), g.sub(g.const(1.0), g.mul(mirror, g.const(2.0)))))
    uneven = g.mask(_sample_level0(_patches(g, xy, 32000.0)), "g", "RGB")
    clock = g.add(g.mul(time, look("ShoreSpeed")), g.mul(g.sub(uneven, g.const(0.5)), look("ShoreWobble")))     # _shore_phase
    x = g.one_input(unreal.MaterialExpressionFrac, g.add(g.mul(dist01, look("ShoreBands")), clock))
    return out, x, _surf_size(g, look, dist01, stand, _sample_level0(_patches(g, xy)))


def _surf_height(g, look, x, size, height):
    """How far (cm) the water stands above the sea at x of a wave (_surf_wave)."""
    def risen(t):                                    # the integral of a hump: 0 at t = 0, 1 at t = 1
        t = g.sat(t)
        late = g.maxn(g.sub(t, g.const(0.5)), g.const(0.0))
        return g.sub(g.mul(g.mul(t, t), g.const(2.0)), g.mul(g.mul(late, late), g.const(4.0)))
    crest = g.add(risen(g.mul(g.sub(x, g.const(0.88)), g.const(1.0 / 0.12))),
                  risen(g.mul(g.sub(g.const(0.44), x), g.const(1.0 / 0.44))))
    # 0.06 = what a hump holds, in bands; a band is 40 m / ShoreBands wide
    return g.mul(g.mul(crest, size), g.div(g.mul(height, g.const(0.06 * 4000.0)), look("ShoreBands")))


def _shore_foam(g, look, dist01, clock, relief, lace, openness=None, patches=None, thick=None):
    """Foam along the shore, 0..1, from T_WaterShore's distance. thick: metres of water over the ground here and now. openness: _surf_openness; there the bands are
    breakers, with a closed white front and a carpet of torn foam behind it. patches: _patches."""
    # the rim at the waterline swells with every wash that arrives and thins out between them
    arrive = _run_up(g, clock)
    rim = g.mul(g.one_minus(g.sat(g.div(dist01, look("ShoreRim")))), g.lerp(g.const(0.45), g.const(1.0), arrive))
    # bands that travel towards the shore: a steep front, and foam that thins out behind it (out to sea, where the
    # fraction grows; so the ramp is what is left of it)
    phase = g.one_minus(g.one_input(unreal.MaterialExpressionFrac,
                                    g.add(g.add(g.mul(dist01, look("ShoreBands")), g.add(clock, g.const(0.07))),
                                          g.mul(lace, g.const(0.06)))))       # (0.07: white from half-way up the face)
    front = g.mul(phase, g.mul(phase, phase))
    front = g.mul(front, g.sat(g.mul(g.one_minus(phase), g.const(12.0))))
    reach = g.one_minus(g.sat(g.div(dist01, look("ShoreReach"))))
    band = g.mul(front, g.mul(reach, g.const(0.9)))
    if openness is not None:
        broken = _breaking(g, patches)
        white = g.sat(g.mul(g.sub(phase, g.const(0.78)), g.const(8.0)))
        white = g.mul(white, g.sat(g.mul(g.one_minus(phase), g.const(40.0))))
        # behind it the foam thins out slowly; before it, the water it falls into is churned as well
        trail = g.mul(g.mul(phase, g.lerp(phase, g.const(1.0), g.const(0.35))), g.const(0.85))
        churned = g.mul(g.sat(g.one_minus(g.mul(phase, g.const(1.0 / 0.2)))), g.const(0.68))
        surf = g.maxn(g.mul(white, g.const(1.2)), g.maxn(trail, churned))
        surf = g.mul(g.mul(surf, _surf_reach(g, look, dist01)), broken)
        band = g.lerp(band, surf, openness)
    cover = g.maxn(rim, band)
    if thick is not None:
        # The waves push the sheet of the sea up the sand, and it ends where its triangles meet the ground: a white sheet
        # was cut off there along straight lines. Over the last hand's breadth of water the foam tears instead.
        cover = g.mul(cover, g.sat(g.add(g.mul(thick, g.const(1.0 / 0.11)), g.const(0.02))))
    return _flood(g, cover, g.lerp(relief, lace, g.const(0.35)), look("FoamSharp"))


def _plunge(g, xy, time, average):
    """(foam cover, normal xy) of the place where the falls hit the water: Plunge = x, y, radius (cm), strength. Waves of
    2 m, 1.1 m and 60 cm run out from it over the lake, in broken arcs: water that boils sends no even rings, and on a calm lake
    even rings mirror the shore as stripes."""
    at = g.vector("Plunge", (0.0, 0.0, 1000.0), 0.0)
    off = g.sub(xy, g.mask(at, "rg"))
    r = g.sqrt(g.add(g.dot(off, off), g.const(1.0)))
    near = g.mul(g.sat(g.one_minus(g.div(r, g.mask(at, "b")))), at, "", "A")
    wide = g.mul(g.sat(g.one_minus(g.div(r, g.mul(g.mask(at, "b"), g.const(4.0))))), at, "", "A")
    bent = _patches(g, xy, 2600.0, g.add(near, wide))

    def train(length_cm, cycles, warp, share):
        """Deep water: cycles a second = sqrt(g / 2 pi length)."""
        phase = g.add(g.sub(g.mul(r, g.const(1.0 / length_cm)), g.mul(time, g.const(cycles))),
                      g.mul(g.mask(bent, warp), g.const(2.5)))
        there = g.mask(bent, share)
        return g.mul(g.mul(g.sin(phase), g.mul(there, there)), _visible(g, average, g.const(1.0 / length_cm)))
    swell = g.add(g.add(train(200.0, 0.88, "r", "g"), train(110.0, 1.19, "b", "r")), train(60.0, 1.61, "g", "b"))
    # (white where it falls, then scraps that drift out and dissolve)
    white = g.add(g.mul(near, g.const(2.0)), g.mul(g.mul(wide, wide), g.const(0.62)))
    return white, g.mul(g.div(off, r), g.mul(swell, g.add(g.mul(g.mul(wide, wide), g.const(0.36)), g.mul(near, g.const(0.40)))))


def _tangent_to_world(g, n):
    """A tangent-space vector in world space, or None where the editor does not take the node's settings."""
    try:
        node = MEL.create_material_expression(g.mat, unreal.MaterialExpressionTransform, g.x, g.y)
        node.set_editor_property("transform_source_type", unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_TANGENT)
        node.set_editor_property("transform_type", unreal.MaterialVectorCoordTransform.TRANSFORM_WORLD)
        return node if g.link(n, "", node, "") else None
    except Exception as e:  # noqa: BLE001
        C.warn(f"{g.name}: no tangent to world transform: {e}")
        return None


def build_water(mpc=None):
    """M_DA_Water - the sea and the lake (single layer water).

    * WAVE_SLOTS Gerstner slots (Wave<i>A / B / C vector parameters, filled per instance from Data/water.json) displace
      the surface (world position offset) and give the analytic normal; all phases are computed in cycles
      because the Sine / Cosine nodes have a period of 1. The amplitudes are scaled by T_WaveMask (MaskAmount)
      and flattened towards the far rings of SM_Ocean (WaveFadeStart / End). Same formulas as
      Source/.../Public/DAWaterWaves.h, so floating things ride exactly this surface.
    * World-space normal = wave normal + wind ripples (_open_water_ripples). Whatever wave is too small for the
      pixels at a distance leaves the normal and widens the roughness instead (_footprints, _open_water_rough).
      Beyond the fine mesh the waves go on in the shading alone.
    * Foam (base colour, with opacity = its coverage of the water): a rim and bands of wash along the shore from
      T_WaterShore's distance, and whitecaps where the Gerstner fold term is among the highest 2 % (FoldRef) - now, or
      a moment ago: the pattern is looked up at the water's resting place, so the foam stays behind on the water
      while the crest runs on.
    * Body: scatter and absorption per instance (1/cm; _water_body), shallow water clearer and brighter, crests
      against the sun lit from behind (CrestGlow)."""
    return _built_with_branches("M_DA_Water", lambda g: _draw_water(g, mpc))


def _draw_water(g, mpc):
    ok = _use_slw(g)
    g.settings(tangent_space_normal=False)
    wp = g.node(unreal.MaterialExpressionWorldPosition)
    try:
        # the resting position in the pixel shader too (by default it sees the displaced one there), so the
        # normal and the foam are evaluated at exactly the point the vertex shader displaced
        wp.set_editor_property("world_position_shader_offset",
                               unreal.WorldPositionIncludedOffsets.WPOS_EXCLUDE_ALL_SHADER_OFFSETS)
    except Exception:  # noqa: BLE001 - cosmetic: the waves move a point by well under a wavelength
        pass
    xy = g.mask(wp, "rg")
    time = g.node(unreal.MaterialExpressionTime)

    # ---- island-wide maps: uv = (xy - min) / size, row 0 = north
    iuv = g.add(g.mul(xy, g.const(1.0 / ISLAND_SIZE_CM)), g.const(-ISLAND_MIN_CM / ISLAND_SIZE_CM))
    iu, iv = g.mask(iuv, "r"), g.mask(iuv, "g")
    # MirrorY = 1 when the level had to be built with a mirrored Y axis (build.py axis check)
    mirror = g.scalar("MirrorY", 0.0)
    iuv = g.append(iu, g.lerp(iv, g.one_minus(iv), mirror))

    # ---- amplitude scale m = wave mask * far fade * WaveAmount
    mask_tex = T("T_WaveMask")
    mask_amount = g.scalar("MaskAmount", 0.0)
    if mask_tex is not None:
        mask_node = _sample_level0(g.tex("", mask_tex, S_MSK, iuv, param=False, clamp=True))
        mask = g.lerp(g.const(1.0), mask_node, mask_amount, "", "R")
    else:
        mask = g.const(1.0)
    cheb = g.maxn(g.one_input(unreal.MaterialExpressionAbs, g.mask(xy, "r")),
                  g.one_input(unreal.MaterialExpressionAbs, g.mask(xy, "g")))
    fade_start = g.scalar("WaveFadeStart", WAVE_FADE_START)
    fade_end = g.scalar("WaveFadeEnd", WAVE_FADE_END)
    fade_t = g.sat(g.div(g.sub(cheb, fade_start), g.maxn(g.sub(fade_end, fade_start), g.const(1.0))))
    fade = g.one_minus(g.mul(g.mul(fade_t, fade_t), g.sub(g.const(3.0), g.mul(fade_t, g.const(2.0)))))
    wave_amount = g.scalar("WaveAmount", 1.0)
    m = g.mul(g.mul(mask, fade), wave_amount)
    # for the shading: what the mask takes away towards the edge of the fine mesh comes back
    far_t = g.sat(g.mul(g.sub(cheb, g.const(FAR_SEA_START)), g.const(1.0 / (FAR_SEA_END - FAR_SEA_START))))
    far_sea = g.mul(g.mul(g.mul(far_t, far_t), g.sub(g.const(3.0), g.mul(far_t, g.const(2.0)))), mask_amount)
    m_shade = g.op(unreal.MaterialExpressionMin, g.add(m, g.mul(far_sea, wave_amount)), g.maxn(wave_amount, m))

    # ---- Gerstner sum (see DAWater::Evaluate). The displacement takes every wave in full; slope and fold leave out
    # those too short for the pixels (PixelDepth exists in the pixel shader only, so it must not reach the offset).
    look = _Look(g)
    along, average, _depth = _footprints(g, look)
    off_xy = off_z = slope = fold = lost = None
    trails = [None] * len(TRAIL_AGES)
    for i in range(1, WAVE_SLOTS + 1):
        a = g.vector(f"Wave{i}A", (0.0, 0.0, 0.0), 0.0)     # dir.x / L, dir.y / L, speed / L, phase / 2 pi
        b = g.vector(f"Wave{i}B", (0.0, 0.0, 0.0), 0.0)     # A, s A, k A, k s A
        c = g.vector(f"Wave{i}C", (1.0, 0.0, 0.0), 0.0)     # dir.x, dir.y, 1 / L
        cycles = g.add(g.sub(g.dot(g.mask(a, "rg"), xy), g.mul(time, a, "", "B")), a, "", "A")
        s, co = g.sin(cycles), g.cos(cycles)
        d = g.mask(c, "rg")
        w = _visible(g, along, g.mask(c, "b"))
        # a whitecap is wider than a wave is long: it is worth drawing a good deal farther out
        w_fold = _visible(g, average, g.mask(c, "b"))
        terms = (g.mul(d, g.mul(b, co, "G", "")), g.mul(b, s, "R", ""), g.mul(d, g.mul(g.mul(b, co, "B", ""), w)),
                 g.mul(g.mul(b, s, "A", ""), w_fold), g.mul(g.mul(b, b, "B", "B"), _lost(g, w)))
        if off_xy is None:
            off_xy, off_z, slope, fold, lost = terms
        else:
            off_xy, off_z = g.add(off_xy, terms[0]), g.add(off_z, terms[1])
            slope, fold, lost = g.add(slope, terms[2]), g.add(fold, terms[3]), g.add(lost, terms[4])
        if i <= TRAIL_SLOTS:
            for j, age in enumerate(TRAIL_AGES):
                back = g.sin(g.add(cycles, g.mul(a, g.const(age), "B", "")))
                part = g.mul(g.mul(b, back, "A", ""), w_fold)
                trails[j] = part if trails[j] is None else g.add(trails[j], part)
    lift_z = g.mul(off_z, m)
    shore_tex = T("T_WaterShore")
    shore_amount = g.scalar("ShoreAmount", 0.0)
    surf_height = g.scalar("SurfHeight", SURF_HEIGHT)
    offset = g.append(g.mul(off_xy, m), lift_z)
    if shore_tex is not None and mask_tex is not None:
        offset = g.add(offset, g.mul(_surf_lift(g, look, shore_tex, iuv, xy, time, g.mask(mask_node, "b", "RGB"), mirror,
                                                surf_height), shore_amount))
    g.out(offset, unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)

    # ---- normal: waves + ripples
    ripples, ripple_lost = _open_water_ripples(g, look, xy, time, average)
    n_xy = g.sub(ripples, g.mul(slope, m_shade))
    depth01 = dist01 = openness = None
    foam_xy = xy
    patches = _patches(g, xy)
    if shore_tex is not None:
        sh = g.tex("", shore_tex, S_MSK, iuv, param=False, clamp=True)
        depth01 = g.mask(sh, "r")                # 0 at the waterline .. 1 at >= 8 m
        dist01 = g.mask(sh, "g")                 # 0 at the waterline .. 1 at >= 40 m from the shore
        # beyond the last band of wash nothing of the shore is left
        inshore = g.mul(g.sub(g.maxn(look("ShoreReach"), look("ShoreRim")), dist01), shore_amount)
        clock = _shore_phase(g, xy, time, look("ShoreSpeed"), look("ShoreWobble"), when=inshore)
        if mask_tex is not None:
            openness = g.mask(mask_node, "g", "RGB")
            tilt, shift = _surf_relief(g, look, shore_tex, iuv, dist01, clock, g.mask(mask_node, "b", "RGB"), mirror,
                                       patches, average, surf_height)
            n_xy = g.add(n_xy, g.mul(tilt, shore_amount))
            foam_xy = g.add(xy, g.mul(shift, shore_amount))
        # what stands over the ground here: the still water's depth (B of the shore map: finer than R near the waterline)
        # and the waves on it (from the vertices: worked out again per pixel it took the shore map three more times, and
        # it is the triangles that meet the ground)
        risen = g.one_input(unreal.MaterialExpressionVertexInterpolator, g.mask(offset, "b"))
        thick = g.add(g.mul(g.sub(g.mask(sh, "b"), g.const(0.5)), g.const(2.0 * SHORE_GROUND_M)), g.mul(risen, g.const(0.01)))
    plunge, rings = _plunge(g, xy, time, average)
    n_xy = g.add(g.add(n_xy, rings), _facing(g, _ripple_variance(g, look)))
    n_z = g.maxn(g.sub(g.const(1.0), g.mul(fold, m_shade)), g.const(0.05))
    normal = g.one_input(unreal.MaterialExpressionNormalize, g.append(n_xy, n_z))
    g.out(_lift_reflection(g, normal, look("ReflectLift")), unreal.MaterialProperty.MP_NORMAL)

    # ---- foam
    sun = _sun(g, mpc)
    # whitecaps: not in sheltered water (m)
    def cresting(term, reference, start, gain):
        # (a gust must not bring the start down to flat water: harbours would foam)
        start = g.maxn(start, g.const(0.25))
        return g.sat(g.mul(g.sub(g.div(g.mul(term, m_shade), reference), start), gain))

    # Gusts: the wind is stronger in some places (hundreds of metres wide, moving with it), so whitecaps come in groups
    # with bare sea in between. Without them the wave sum repeats its crests in even rows, plain to see from above.
    # (the two copies of a ripple tile run either side of the wind: their sum is its heading, 1.88 long)
    wind = g.add(g.mask(look("RippleLA"), "rg"), g.mask(look("RippleLB"), "rg"))
    drift = g.sub(xy, g.mul(wind, g.mul(time, g.const(260.0))))
    crests = g.scalar("Crest", 0.0)
    gust = g.mask(_patches(g, drift, 90000.0, g.mul(crests, m_shade)), "b")
    calm = g.mul(g.sub(g.const(0.5), gust), g.scalar("Gusts", 0.8))
    # No two whitecaps are the same size: one crest breaks far and the next hardly at all.
    calm = g.add(calm, g.mul(g.sub(g.const(0.5), g.mask(patches, "r", "RGB")), g.scalar("CrestVariety", 0.6)))
    breaking = cresting(fold, g.scalar("FoldRef", 1.0), g.add(g.scalar("CrestStart", 0.92), calm), g.scalar("CrestGain", 2.0))
    trail = None
    trail_ref, trail_start = g.scalar("FoldRefTrail", 1.0), g.scalar("TrailStart", 0.75)
    trail_start = g.add(trail_start, calm)
    for j, (term, age) in enumerate(zip(trails, TRAIL_AGES), 1):
        old = g.mul(cresting(term, trail_ref, trail_start, g.const(2.5)), g.scalar(f"TrailFade{j}", round(math.exp(-age / 2.2), 3)))
        trail = old if trail is None else g.maxn(trail, old)
    # Most of the sea is bare: where no crest breaks, none has, no falls come down and no wash runs, no foam is looked up
    whitecap = g.mul(g.maxn(breaking, trail), crests)
    foaming = g.maxn(whitecap, plunge)
    if shore_tex is not None:
        foaming = g.maxn(foaming, inshore)
    relief, lace, bubbles, light = _open_water_foam(g, look, foam_xy, time, sun, foaming)

    shore_strength = look("ShoreFoam")
    shore_foam = None
    if shore_tex is not None:
        shore_foam = g.mul(g.mul(_shore_foam(g, look, dist01, clock, relief, lace, openness, patches, thick), shore_strength), shore_amount)
    # The wind tears the foam: the same picture in patches of 26 m by 17 m, a little longer along it, and bent out of
    # shape over some 20 m. (Five times as long as wide and dead straight, every whitecap was a comb seen from above.)
    foam_tex, blob_ch, _lace_ch = _foam_texture()
    along_wind = g.dot(xy, wind)
    across_wind = g.sub(g.mul(g.mask(xy, "g"), g.mask(wind, "r")), g.mul(g.mask(xy, "r"), g.mask(wind, "g")))
    bend = g.mul(g.mask(patches, "gb", "RGB"), g.const(0.5))
    streaks, = g.reads(whitecap, g.add(g.append(g.mul(along_wind, g.const(1.0 / 4900.0)),
                                                g.mul(across_wind, g.const(1.0 / 3200.0))), bend), [("", foam_tex, S_LIN)])
    streaks = g.mask(streaks, blob_ch.lower())
    thin = g.lerp(g.const(1.0), g.lerp(g.const(0.12), g.const(1.0), streaks), g.scalar("Streaks", 0.6))
    # white water on the crest itself; what it left behind tears into threads and fades
    # (at most 0.8 of it: a crest far over the start closed into a solid white patch)
    crest_foam = _flood(g, g.mul(breaking, g.const(0.8)), g.lerp(g.lerp(relief, lace, g.const(0.35)), streaks, g.const(0.4)), look("FoamSharp"))
    # (never closed: seen from close by there is dark water in every whitecap)
    old_foam = _flood(g, g.mul(trail, g.scalar("Trail", 1.0)), g.lerp(g.lerp(relief, lace, g.const(0.4)), streaks, g.const(0.5)),
                      look("FoamSharp"))
    # (the wind tears what lies behind; the crest that is breaking now is white water)
    crest_foam = g.mul(g.maxn(crest_foam, g.mul(old_foam, thin)), crests)
    foam = g.sat(g.maxn(shore_foam, crest_foam)) if shore_foam is not None else g.sat(crest_foam)
    # under the falls the water is white, torn into threads farther out
    foam = g.maxn(foam, _flood(g, g.op(unreal.MaterialExpressionMin, plunge, g.const(0.86)), g.lerp(relief, lace, g.const(0.35)), look("FoamSharp")))
    foam, foam_bright = _foam_body(g, foam, bubbles, light)

    lost = g.add(ripple_lost, g.mul(lost, g.mul(g.mul(m_shade, m_shade), g.const(0.5))))
    g.out(g.lerp(_open_water_rough(g, look, lost), look("FoamRough"), foam), unreal.MaterialProperty.MP_ROUGHNESS)
    g.out(g.lerp(look("Specular"), g.const(0.5), foam), unreal.MaterialProperty.MP_SPECULAR)
    g.out(g.const(0.0), unreal.MaterialProperty.MP_METALLIC)

    # ---- water body colour (1/cm)
    scatter = g.vector("ScatterColor", (0.0002, 0.0018, 0.0022))
    absorb = g.vector("Absorption", (0.0045, 0.0006, 0.0004))
    if depth01 is not None:
        shallow = g.mul(g.one_minus(depth01), shore_amount)
        scatter = g.mul(scatter, g.lerp(g.const(1.0), look("ShallowScatter"), shallow))
        absorb = g.mul(absorb, g.lerp(g.const(1.0), look("ShallowAbsorption"), shallow))
    seen = _seen_drop(g)
    path = _path_scale(g, look("PathCorrection"), depth01, seen)
    scatter, absorb = g.mul(scatter, path), g.mul(absorb, path)
    glow = g.scalar("CrestGlow", 0.0)
    if mpc is not None:
        # The sun behind a crest shines through its thin top. The collection's vector points to the sun, the camera
        # vector to the camera: their negative dot product is 1 when looking straight into it.
        against = g.sat(g.mul(g.dot(g.node(unreal.MaterialExpressionCameraVectorWS), sun), g.const(-1.0)))
        against = g.mul(against, against)
        thin = g.sat(g.mul(lift_z, g.const(1.0 / 60.0)))
        lit = g.mul(g.mul(g.mul(against, against), thin), g.one_minus(night_factor(g, mpc)))
        scatter = g.mul(scatter, g.add(g.mul(lit, glow), g.const(1.0)))
    if ok:
        _refraction(g, look, g.mul(depth01, g.const(REFRACTION_REF_CM)) if depth01 is not None else g.const(100.0),
                    flat_fade=True)
    foam_color = g.mul(g.vector("FoamColor", FOAM_COLOR), foam_bright)
    if ok:
        # (a ray that passes over the bed ends on the bare plate under the open sea, twice as bright as a bed)
        passed = g.sat(g.mul(g.sub(seen, g.const(2500.0)), g.const(1.0 / 1500.0)))
        _slw_output(g, scatter, absorb, g.lerp(g.const3((1.0, 1.0, 1.0)), g.const3((0.47, 0.44, 0.56)), passed))
        _temporal(g, _ripple_run(g, look, foam, depth01))
        # the foam's own colour: the engine multiplies it by the opacity
        g.out(foam_color, unreal.MaterialProperty.MP_BASE_COLOR)
        g.out(g.mul(foam, look("FoamOpacity")), unreal.MaterialProperty.MP_OPACITY)
    else:
        g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT)
        g.out(g.lerp(g.mul(scatter, g.const(300.0)), foam_color, foam), unreal.MaterialProperty.MP_BASE_COLOR)
        g.out(g.lerp(g.const(0.85), g.const(1.0), foam), unreal.MaterialProperty.MP_OPACITY)


def _rain_rings(g, tex, uv, time, speed, offset):
    """One layer of expanding rings from T_Ripples (R = ring profile, GB = direction, A = time offset):
    f = frac(A + t), tf = f - 1 + R, h = saturate(1 - f) * R * sin(clamp(tf * 9, 0, 3) * pi)."""
    s = g.tex("", tex, S_LIN, uv, param=False)
    f = g.one_input(unreal.MaterialExpressionFrac, g.add(g.add(g.mul(time, speed), g.const(offset)), s, "", "A"))
    tf = g.add(g.sub(f, g.const(1.0)), s, "", "R")
    # clamp(tf * 9, 0, 3) * pi radians = 1.5 * saturate(tf * 3) cycles
    ring = g.sin(g.mul(g.sat(g.mul(tf, g.const(3.0))), g.const(1.5)))
    h = g.mul(g.mul(g.one_minus(f), s, "", "R"), ring)
    direction = g.sub(g.mul(g.mask(s, "gb", "RGB"), g.const(2.0)), g.const(1.0))
    return g.mul(direction, h)


# mean of the two nets _caustic_net lays over each other (Tools/tests/test_water_pipeline.py measures T_Caustics)
CAUSTIC_MEAN = 0.24
CAUSTIC_SQUARE_MEAN = 0.062       # ... and of its square


def _caustic_net(g, tex, uv, time, when=None):
    """Moving caustics, 0..1: two copies of T_Caustics drifting across each other. Mostly the smaller of the two, so
    the net keeps breaking up and closing again instead of sliding along. when: see Graph.reads."""
    c1p = g.node(unreal.MaterialExpressionPanner, speed_x=0.03, speed_y=0.018)
    g.link(uv, "", c1p, "Coordinate")
    g.link(time, "", c1p, "Time")
    c2p = g.node(unreal.MaterialExpressionPanner, speed_x=-0.022, speed_y=0.027)
    g.link(g.mul(uv, g.const(1.37)), "", c2p, "Coordinate")
    g.link(time, "", c2p, "Time")
    c1, c2 = (g.mask(g.tex("", tex, S_LIN, p, param=False) if when is None else g.reads(when, p, [("", tex, S_LIN)])[0], "r")
              for p in (c1p, c2p))
    return g.lerp(g.op(unreal.MaterialExpressionMin, c1, c2), g.maxn(c1, c2), g.const(0.4))


def build_pool_water(mpc=None):
    """M_DA_PoolWater - still water in basins (fountain pools, hot springs): single layer water without
    displacement, small quick detail ripples (WaveScale / WaveSpeed / WaveStrength, world aligned) and
    expanding rain rings where the fountains' droplets fall (T_Ripples, Ripple / RippleScale / RippleSpeed), and by
    day a net of caustics on whatever is seen through it (PoolCaustics; the engine fades it in over the first half
    metre). How clear it is comes from the palette (turbidity)."""
    g = Graph("M_DA_PoolWater")
    ok = _use_slw(g)
    wp = g.node(unreal.MaterialExpressionWorldPosition)
    xy = g.mask(wp, "rg")
    time = g.node(unreal.MaterialExpressionTime)
    uv1 = g.mul(xy, g.scalar("WaveScale", 0.0045))
    wt = g.mul(time, g.scalar("WaveSpeed", 6.0))
    swell = T("T_WaterNormal")
    detail = _detail_normals(g, uv1, wt, [(swell, 1.0, 0.015, 0.008, None), (swell, 0.37, -0.011, 0.017, None)])
    n_xy = g.mul(detail, g.scalar("WaveStrength", 0.6))
    rings_tex = T("T_Ripples")
    # (declared even without the ring texture, so instances can always set them)
    ripple, ripple_scale, rspeed = g.scalar("Ripple", 0.6), g.scalar("RippleScale", 0.5), g.scalar("RippleSpeed", 1.0)
    if rings_tex is not None:
        ruv = g.mul(xy, g.mul(ripple_scale, g.const(0.01)))     # texture tiles per metre
        rings = g.add(_rain_rings(g, rings_tex, ruv, time, rspeed, 0.0),
                      _rain_rings(g, rings_tex, g.add(g.mul(ruv, g.const(1.63)), g.const(0.37)), time, rspeed, 0.5))
        n_xy = g.add(n_xy, g.mul(rings, ripple))
    g.out(g.one_input(unreal.MaterialExpressionNormalize, g.append(n_xy, g.const(1.0))),
          unreal.MaterialProperty.MP_NORMAL)
    g.out(g.scalar("RoughNear", 0.06), unreal.MaterialProperty.MP_ROUGHNESS)
    g.out(g.scalar("Specular", 0.255), unreal.MaterialProperty.MP_SPECULAR)
    g.out(g.const(0.0), unreal.MaterialProperty.MP_METALLIC)
    scatter = g.vector("ScatterColor", (0.0005, 0.002, 0.0024))
    absorb = g.vector("Absorption", (0.004, 0.0006, 0.0004))
    # (only on level water: this master also covers the sides of glasses and tanks)
    level = g.sat(g.mask(g.node(unreal.MaterialExpressionVertexNormalWS), "b"))
    path = _path_scale(g, g.mul(level, g.scalar("PathCorrection", 1.0)))
    scatter, absorb = g.mul(scatter, path), g.mul(absorb, path)
    caustic_scale, caustic_amount = g.scalar("PoolCausticSize", 1.4), g.scalar("PoolCaustics", 1.2)
    caustics_tex = T("T_Caustics")
    behind = None
    if caustics_tex is not None:
        net = _caustic_net(g, caustics_tex, g.div(xy, g.mul(caustic_scale, g.const(100.0))), time)
        by_day = g.mul(caustic_amount, level)
        if mpc is not None:
            by_day = g.mul(by_day, g.one_minus(night_factor(g, mpc)))
        behind = g.add(g.mul(g.sub(net, g.const(CAUSTIC_MEAN)), by_day), g.const(1.0))
        # not aware of shadows, so it stays moderate
        behind = g.maxn(g.op(unreal.MaterialExpressionMin, behind, g.const(2.0)), g.const(0.6))
    if ok:
        far = g.maxn(g.node(unreal.MaterialExpressionPixelDepth), g.const(100.0))
        shift = g.div(g.mul(g.scalar("RefractionScale", 0.07), g.const(50.0)), far)
        g.out(g.add(g.op(unreal.MaterialExpressionMin, shift, g.scalar("RefractionMax", 0.06)), g.const(1.0)),
              unreal.MaterialProperty.MP_REFRACTION)
        _slw_output(g, scatter, absorb, behind)
        _temporal(g)
        g.out(g.const3((0.0, 0.0, 0.0)), unreal.MaterialProperty.MP_BASE_COLOR)
        g.out(g.const(0.0), unreal.MaterialProperty.MP_OPACITY)
    else:
        g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT)
        g.out(g.mul(scatter, g.const(300.0)), unreal.MaterialProperty.MP_BASE_COLOR)
        g.out(g.const(0.85), unreal.MaterialProperty.MP_OPACITY)
    return g.finish()


# M_DA_River: height over the sea (cm) within which a river turns into sea water; and, either side of the lake's
# level, the height within which it is lake water / the height over which that fades
RIVER_SEA_BLEND_CM = 100.0
RIVER_LAKE_NEAR_CM, RIVER_LAKE_BLEND_CM = 7.0, 3.0


def build_river(mpc=None):
    """M_DA_River - flowing water on the river ribbons (single layer water).
    UV0 = (metres across, metres along the stream); the FBX import flips V, so downstream is -V here and the
    layers are sampled at V + Time * Flow. UV1 = (foam: rapids / cascades, bank: 1 at the water's edge - also
    V-flipped by the import, hence BankFlip). Two normal layers and the foam drift downstream at different
    speeds; white water where UV1 says so and a lacy line along the banks."""
    return _built_with_branches("M_DA_River", lambda g: _draw_river(g, mpc))


def _draw_river(g, mpc):
    ok = _use_slw(g)
    uv0 = g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=0)
    uv1 = g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=1)
    time = g.node(unreal.MaterialExpressionTime)
    flow = g.scalar("Flow", 1.2)
    travel = g.mul(time, flow)                # metres the surface has moved
    u, v = g.mask(uv0, "r"), g.mask(uv0, "g")

    def flowing(scale, speed, u_shift, along=1.0):
        """UV of a layer with tiles of 1 / scale metres drifting downstream at speed * Flow; `along` times as long
        down the stream as across it."""
        return g.append(g.add(g.mul(u, g.const(scale)), g.const(u_shift)),
                        g.mul(g.add(v, g.mul(travel, g.const(speed))), g.const(scale / along)))

    # 1 on the lower half of the island: which of the two waters the parameters are read for (switches where
    # neither shows)
    wp = g.node(unreal.MaterialExpressionWorldPosition)
    z = g.mask(wp, "b")
    sea_side = g.sat(g.sub(g.mul(g.scalar("LakeLevel", 3000.0), g.const(0.5)), z))
    look = _Look(g, sea_side)
    _along, average, _depth = _footprints(g, look)

    def seen(length):
        """The weight of a ripple of `length` cm. The mip-maps keep it for longer (the upscaler asks for sharp ones), and
        what was left broke the trees in the river into green specks."""
        return _visible(g, average, g.const(1.0 / length))

    swell = T("T_WaterNormal")
    ripple = TX("T_WaterDetailN", "T_WaterNormal")
    # The current draws the surface out a little along the stream (a slope down the stream shrinks with it; three times
    # as long as wide it looked like motion blur), and there are fast and slack stretches: one even pattern from bank to
    # bank is hammered glass, not a river.
    n1 = g.mul(g.mask(g.tex("", swell, S_NRM, flowing(1.0 / 3.0, 1.0, 0.0, 1.4), param=False), "rg", "RGB"), g.append(g.const(1.0), g.const(0.71)))
    n2 = g.mask(g.tex("", ripple, S_NRM, flowing(1.0 / 1.3, 0.88, 0.37), param=False), "rg", "RGB")
    # (and the wrinkles of a hand's width that make a surface sharp close by; without them it is frosted glass)
    n3 = g.mask(g.tex("", ripple, S_NRM, flowing(1.0 / 0.47, 0.95, 0.71), param=False), "rg", "RGB")
    slack = g.tex("", TX("T_WaterPatches", "T_Noise"), S_LIN, flowing(1.0 / 26.0, 0.25, 0.0, 3.0), param=False)
    lively = g.lerp(g.const(0.35), g.const(1.55), slack, "", "", "R")
    n_xy = g.add(g.add(g.mul(n1, seen(38.0)), g.mul(n2, seen(16.0))), g.mul(g.mul(n3, g.const(0.7)), seen(6.0)))
    n_xy = g.mul(g.mul(n_xy, lively), g.scalar("WaveStrength", 0.5))

    foam_tex, blob_ch, lace_ch = _foam_texture()
    f1 = g.tex("", foam_tex, S_LIN, flowing(1.0 / 2.5, 0.97, 0.0), param=False)
    f2 = g.tex("", foam_tex, S_LIN, flowing(1.0 / 1.1, 1.07, 0.5), param=False)
    relief = g.add(g.mul(f1, g.const(0.6), blob_ch), g.mul(f2, g.const(0.4), blob_ch))
    lace = g.add(g.mul(f1, g.const(0.6), lace_ch), g.mul(f2, g.const(0.4), lace_ch))
    foam_sharp = g.scalar("FoamSharp", 2.4)
    rapids_in = g.mask(uv1, "r")
    bank_raw = g.mask(uv1, "g")
    bank = g.lerp(bank_raw, g.one_minus(bank_raw), g.scalar("BankFlip", 1.0))
    # (never closed: between the foam of a rapid the dark water shows)
    rapids = _flood(g, g.mul(rapids_in, g.scalar("RapidsCover", 0.74)), relief, foam_sharp)
    # (threads and flecks caught by the bank, not an even fringe: that is a painted kerb along both sides)
    bank_foam = _flood(g, g.mul(g.sat(g.mul(g.sub(bank, g.const(0.82)), g.const(5.5))), g.const(0.42)),
                       g.lerp(relief, lace, g.const(0.3)), foam_sharp)
    bubbles = g.add(g.mul(f1, g.const(0.5), "B"), g.mul(f2, g.const(0.5), "B"))
    # (white water thins out before the water ends, or the edge of the surface cuts it off like paper)
    rapids = g.mul(rapids, g.one_minus(_smooth01(g, g.sat(g.mul(g.sub(bank, g.const(0.80)), g.const(5.5))))))
    foam = g.sat(g.mul(g.add(rapids, bank_foam), g.scalar("Foam", 1.0)))
    # Foam lies some centimetres thick, and the sun shows it: the slope of its relief over 3 cm. Lit like the flat water
    # under it, it was white paint.
    step = 0.03 / 2.5
    here = g.mask(f1, blob_ch.lower(), "RGB")

    def rise(du, dv):
        uv = g.add(flowing(1.0 / 2.5, 0.97, 0.0), g.append(g.const(du), g.const(dv)))
        return g.sub(here, g.mask(g.tex("", foam_tex, S_LIN, uv, param=False), blob_ch.lower(), "RGB"))
    lumps = g.mul(g.append(rise(step, 0.0), rise(0.0, step)), g.const(2.2))
    lumps = g.op(unreal.MaterialExpressionMin, g.maxn(lumps, g.const(-0.7)), g.const(0.7))
    n_xy = g.lerp(n_xy, g.add(g.mul(n_xy, g.const(0.5)), lumps), foam)
    own_normal = g.one_input(unreal.MaterialExpressionNormalize, g.append(n_xy, g.const(1.0)))
    g.out(g.const(0.0), unreal.MaterialProperty.MP_METALLIC)
    # Rapids are full of air: cloudy an arm's length down. Clear as a pool, the boulders in them stand in glass. The
    # colour is the river's own olive (jade is glacier water; between banks of earth it was taken for paint).
    air = g.mul(_smooth01(g, g.sat(g.mul(g.sub(rapids_in, g.const(0.12)), g.const(2.2)))), g.scalar("RapidsAir", 1.0))
    scatter = g.add(g.vector("ScatterColor", (0.0004, 0.0016, 0.0016)), g.mul(air, g.const3((0.0036, 0.0044, 0.0026))))
    absorb = g.add(g.vector("Absorption", (0.004, 0.0007, 0.0005)), g.mul(air, g.const3((0.0036, 0.0028, 0.0060))))
    # Where the river runs into the lake or the sea it turns into that water - colour with the shallow-water
    # tint, ripples, foam, gloss - so no line shows where one surface dips under the other. Told by height: the
    # last metre above the sea, the last centimetres at the lake's level (a river leaves the lake almost level:
    # 3 cm are some 40 m).
    to_sea = _smooth01(g, g.one_minus(g.sat(g.mul(z, g.const(1.0 / RIVER_SEA_BLEND_CM)))))
    off_lake = g.one_input(unreal.MaterialExpressionAbs, g.sub(z, g.scalar("LakeLevel", 3000.0)))
    to_lake = _smooth01(g, g.one_minus(g.sat(g.mul(g.sub(off_lake, g.const(RIVER_LAKE_NEAR_CM)),
                                                   g.const(1.0 / RIVER_LAKE_BLEND_CM)))))
    # (the creek falls through the lake's level far from the lake: rapids are not lake water)
    to_lake = g.mul(to_lake, g.one_minus(g.sat(g.mul(rapids_in, g.const(4.0)))))
    shallow = g.const(0.0)
    shore_foam = g.const(0.0)
    light = None
    # (declared whatever the graph makes of it, so instances can always set it)
    sea_surf = g.scalar("SeaSurfHeight", SURF_HEIGHT)
    near_open = g.maxn(to_lake, to_sea)
    depth_cm = g.const(100.0)

    shore_tex = T("T_WaterShore")
    mirror = g.scalar("MirrorY", 0.0)
    if shore_tex is not None:
        iuv = g.add(g.mul(g.mask(wp, "rg"), g.const(1.0 / ISLAND_SIZE_CM)), g.const(-ISLAND_MIN_CM / ISLAND_SIZE_CM))
        iu, iv = g.mask(iuv, "r"), g.mask(iuv, "g")
        iuv = g.append(iu, g.lerp(iv, g.one_minus(iv), mirror))
        shore = g.tex("", shore_tex, S_MSK, iuv, param=False, clamp=True)
        shallow = g.one_minus(g.mask(shore, "r"))
        depth_cm = g.mul(g.mask(shore, "r"), g.const(REFRACTION_REF_CM))
        world_xy = g.mask(wp, "rg")
        open_relief, open_lace, open_bubbles, light = _open_water_foam(g, look, world_xy, time, _sun(g, mpc), near_open)
        openness, patches = _surf_openness(g, iuv), _patches(g, world_xy)
        clock = _shore_phase(g, world_xy, time, look("ShoreSpeed"), look("ShoreWobble"), when=near_open)
        shore_foam = g.mul(_shore_foam(g, look, g.mask(shore, "g"),
                                       clock,
                                       open_relief, open_lace, openness, patches),
                           look("ShoreFoam"))
    scatter_k = g.lerp(g.const(1.0), look("ShallowScatter"), shallow)          # as in M_DA_Water
    absorb_k = g.lerp(g.const(1.0), look("ShallowAbsorption"), shallow)
    for body, near in (("Lake", to_lake), ("Sea", to_sea)):
        scatter = g.lerp(scatter, g.mul(g.vector(f"{body}Scatter", (0.0003, 0.0017, 0.0019)), scatter_k), near)
        absorb = g.lerp(absorb, g.mul(g.vector(f"{body}Absorption", (0.0043, 0.00065, 0.00045)), absorb_k), near)
    path = _path_scale(g, g.lerp(g.scalar("PathCorrection", 1.0), look("PathCorrection"), near_open))
    scatter, absorb = g.mul(scatter, path), g.mul(absorb, path)
    foam = g.lerp(foam, shore_foam, near_open)
    if shore_tex is not None:
        bubbles = g.lerp(bubbles, open_bubbles, near_open)
        light = None if light is None else g.mul(light, near_open)
    foam, foam_bright = _foam_body(g, foam, bubbles, light)
    ripples, ripple_lost = _open_water_ripples(g, look, g.mask(wp, "rg"), time, average, near_open)
    # the stream's own ripples (tiles of 3 m and 1.3 m) blur with distance as well
    own_rough = g.lerp(g.scalar("RoughNear", 0.07), g.scalar("RoughMax", 0.3),
                       g.sat(g.mul(average, g.const(1.0 / 60.0))))
    rough = g.lerp(own_rough, _open_water_rough(g, look, ripple_lost), near_open)
    g.out(g.lerp(rough, g.lerp(g.const(0.6), look("FoamRough"), near_open), foam), unreal.MaterialProperty.MP_ROUGHNESS)
    specular = g.lerp(g.scalar("Specular", 0.255), look("Specular"), near_open)
    g.out(g.lerp(specular, g.const(0.5), foam), unreal.MaterialProperty.MP_SPECULAR)
    # the open water's ripples lie in world space, the stream's follow the ribbon
    world_normal = _tangent_to_world(g, own_normal)
    if world_normal is not None:
        if shore_tex is not None and openness is not None:
            ripples = g.add(ripples, g.mul(_surf_relief(
                g, look, shore_tex, iuv, g.mask(shore, "g"),
                clock, _surf_stand(g, iuv), mirror,
                patches, average, sea_surf)[0], to_sea))
        open_normal = g.one_input(unreal.MaterialExpressionNormalize, g.append(ripples, g.const(1.0)))
        g.settings(tangent_space_normal=False)
        blend = g.one_input(unreal.MaterialExpressionNormalize, g.lerp(world_normal, open_normal, near_open))
        # (the stream's own ripples: three layers of tiles, 1 + 1 + 0.7^2)
        own = g.mul(g.scalar("WaveStrength", 0.5), g.const(RIPPLE_SLOPE))
        variance = g.lerp(g.mul(g.mul(own, own), g.const(2.49)), _ripple_variance(g, look), near_open)
        blend = g.one_input(unreal.MaterialExpressionNormalize,
                            g.add(blend, g.append(_facing(g, variance), g.const(0.0))))
        g.out(_lift_reflection(g, blend, look("ReflectLift")), unreal.MaterialProperty.MP_NORMAL)
    else:
        g.out(own_normal, unreal.MaterialProperty.MP_NORMAL)
    foam_color = g.lerp(g.vector("FoamColor", (0.92, 0.96, 1.0)),
                        g.lerp(g.vector("LakeFoamColor", FOAM_COLOR), g.vector("SeaFoamColor", FOAM_COLOR), sea_side), near_open)
    if ok:
        _refraction(g, look, depth_cm)
        _slw_output(g, scatter, absorb)
        # (downstream is -V: a second ago the water was that much farther up. Its layers run at 0.88 .. 1.07 of Flow.)
        before = _tangent_to_world(g, g.append(g.append(g.const(0.0), g.mul(flow, g.const(100.0))), g.const(0.0)))
        _temporal(g, None if before is None else g.lerp(before, _ripple_run(g, look, foam), near_open))
        g.out(g.mul(foam_color, foam_bright), unreal.MaterialProperty.MP_BASE_COLOR)
        g.out(g.mul(foam, g.lerp(g.scalar("FoamOpacity", 0.88), look("FoamOpacity"), near_open)),
              unreal.MaterialProperty.MP_OPACITY)
    else:
        g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT)
        g.out(g.lerp(g.mul(scatter, g.const(300.0)), foam_color, foam), unreal.MaterialProperty.MP_BASE_COLOR)
        g.out(g.lerp(g.const(0.8), g.const(1.0), foam), unreal.MaterialProperty.MP_OPACITY)


def build_lava():
    g = Graph("M_DA_Lava")
    uv = g.node(unreal.MaterialExpressionTextureCoordinate)
    uvs = g.mul(uv, g.scalar("Tiling", 0.08))
    p1 = g.node(unreal.MaterialExpressionPanner, speed_x=0.01, speed_y=0.004)
    g.link(uvs, "", p1, "Coordinate")
    p2 = g.node(unreal.MaterialExpressionPanner, speed_x=-0.006, speed_y=0.009)
    g.link(g.mul(uvs, g.const(0.6)), "", p2, "Coordinate")
    a = g.tex("LavaTex", T("T_Lava"), S_COL, p1)
    b = g.tex("LavaTex2", T("T_Lava"), S_COL, p2, param=False)
    heat = g.add(a, b, "RGB", "RGB")
    t = g.node(unreal.MaterialExpressionTime)
    pulse = g.add(g.const(0.85), g.mul(g.one_input(unreal.MaterialExpressionSine, g.mul(t, g.const(0.8))), g.const(0.15)))
    em = g.mul(g.mul(heat, g.scalar("Strength", 18.0)), pulse)
    em = g.mul(em, g.vector("Tint", (1.0, 0.45, 0.12)))
    g.out(em, unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    g.out(g.const3((0.05, 0.02, 0.01)), unreal.MaterialProperty.MP_BASE_COLOR)
    g.out(g.const(0.9), unreal.MaterialProperty.MP_ROUGHNESS)
    return g.finish()


def build_hologram():
    g = Graph("M_DA_Hologram")
    g.settings(blend_mode=unreal.BlendMode.BLEND_ADDITIVE, shading_model=unreal.MaterialShadingModel.MSM_UNLIT, two_sided=True)
    color = g.vector("Color", (0.3, 0.9, 1.0))
    wp = g.node(unreal.MaterialExpressionWorldPosition)
    z = g.one_input(unreal.MaterialExpressionComponentMask, wp, r=False, g=False, b=True, a=False)
    t = g.node(unreal.MaterialExpressionTime)
    lines = g.one_input(unreal.MaterialExpressionSine, g.add(g.mul(z, g.const(0.12)), g.mul(t, g.const(6.0))))
    lines01 = g.add(g.mul(lines, g.const(0.25)), g.const(0.75))
    fres = g.node(unreal.MaterialExpressionFresnel, exponent=2.0)
    rim = g.add(g.const(0.35), fres)
    em = g.mul(g.mul(g.mul(color, lines01), rim), g.mul(g.scalar("Intensity", 4.0), g.scalar("Fade", 1.0)))
    g.out(em, unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    return g.finish()


def build_smoke(mpc=None):
    """M_DA_Smoke - puffs of smoke, steam and mist on spheres. Dense in the middle and gone well before the outline,
    frayed by drifting noise, or a puff reads as a ball."""
    g = Graph("M_DA_Smoke")
    g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT)
    try:
        g.settings(translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)
    except Exception:  # noqa: BLE001
        pass
    color = g.vector("Color", (0.9, 0.9, 0.92))
    g.out(color, unreal.MaterialProperty.MP_BASE_COLOR)
    glow = g.const(0.08)
    if mpc is not None:             # a little light of its own by day; at night it made glowing balls
        glow = g.mul(glow, g.one_minus(g.mul(night_factor(g, mpc), g.const(0.95))))
    g.out(g.mul(color, glow), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    cd = g.node(unreal.MaterialExpressionPerInstanceCustomData, data_index=0)
    facing = g.sat(g.dot(g.node(unreal.MaterialExpressionCameraVectorWS), g.node(unreal.MaterialExpressionPixelNormalWS)))
    noise = T("T_Noise")
    soft = facing
    if noise is not None:
        wp, time = g.node(unreal.MaterialExpressionWorldPosition), g.node(unreal.MaterialExpressionTime)
        side = g.add(g.mask(wp, "r"), g.mul(g.mask(wp, "g"), g.const(0.7)))
        uv = g.append(side, g.sub(g.mul(g.mask(wp, "b"), g.const(-1.0)), g.mul(time, g.const(-25.0))))
        coarse = g.mask(g.tex("", noise, S_LIN, g.mul(uv, g.const(1.0 / 2100.0)), param=False), "r", "RGB")
        fine = g.mask(g.tex("", noise, S_LIN, g.mul(uv, g.const(1.0 / 640.0)), param=False), "r", "RGB")
        fray = g.sub(g.add(g.mul(coarse, g.const(0.6)), g.mul(fine, g.const(0.4))), g.const(0.52))
        soft = g.sat(g.add(facing, g.mul(fray, g.const(1.7))))
    # facing alone at the rim: whatever the noise does there, the outline itself stays invisible
    soft = g.mul(g.mul(soft, soft), g.mul(facing, facing))
    op = g.mul(cd, soft)
    df = g.node(unreal.MaterialExpressionDepthFade, fade_distance_default=300.0)
    g.link(op, "", df, "Opacity")
    g.out(df, unreal.MaterialProperty.MP_OPACITY)
    return g.finish()


def build_beam():
    g = Graph("M_DA_Beam")
    g.settings(blend_mode=unreal.BlendMode.BLEND_ADDITIVE, shading_model=unreal.MaterialShadingModel.MSM_UNLIT, two_sided=True)
    fres = g.node(unreal.MaterialExpressionFresnel, exponent=1.2)
    core = g.one_input(unreal.MaterialExpressionOneMinus, fres)
    em = g.mul(g.mul(g.vector("Tint", (1.0, 0.93, 0.7)), core), g.scalar("Strength", 0.6))
    df = g.node(unreal.MaterialExpressionDepthFade, fade_distance_default=800.0)
    g.link(em, "", df, "Opacity")
    g.out(g.mul(em, df), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    return g.finish()


def _mask(g, src, ch):
    return g.one_input(unreal.MaterialExpressionComponentMask, src, r=ch == "r", g=ch == "g", b=ch == "b", a=False)


def _append(g, a, b):
    n = g.node(unreal.MaterialExpressionAppendVector)
    g.link(a, "", n, "A")
    g.link(b, "", n, "B")
    return n


# M_DA_WaterFlow scalar parameters: (name, fountain default, waterfall default)
FLOW_DEFAULTS = (("FlowSpeed", 2.4, 6.0), ("StreakScale", 1.6, 0.3), ("StreakStretch", 4.0, 5.0),
                 ("FoamScale", 1.0, 0.45), ("FoamSpeed", 1.0, 1.6), ("Contrast", 1.8, 1.6), ("Sparkle", 0.5, 0.35),
                 ("Opacity", 0.55, 0.8), ("Base", 0.25, 0.4), ("Wobble", 1.0, 3.0), ("Breakup", 0.25, 0.75),
                 ("ClumpScale", 1.0, 1.0), ("Neck", 0.0, 0.0))


def build_water_flow(name="M_DA_WaterFlow", waterfall=False, mpc=None):
    """Fountain water: overflow sheets, jets and foam (palette kind "flow", Tools/dai/assets/fountain.py).
    The waterfall (palette kind "waterfall", master M_DA_Waterfall) is the same graph with its own defaults:
    faster, broader streaks, a denser, whiter sheet and a livelier surface - so the falls stream along
    world Z whatever the sheet's UVs are. The white water at their foot belongs to the lake (_plunge).
    World-aligned instead of UV-mapped, so any lathe, tube or ring flows the right way:
      * vertical faces sample T_WaterStreaks (R / B: threads stretched along V) in the two side projections,
        V = world Z (m) + Time * FlowSpeed - streaks fall at FlowSpeed m/s, rise for a negative speed.
        Two layers (the second finer and 1.37x faster) so it never reads as one sliding picture;
      * flat faces churn: the foam channel (G) under two crossing panners (FoamScale, FoamSpeed);
      * opacity = Opacity * lerp(Base, 1, streaks) (+ a little at grazing angles), depth-faded where the
        water meets the pool or the stone; white glints (Sparkle, by day); a slight surface wobble (Wobble, cm);
      * a sheet does not fall evenly: clumps a few metres tall come down in it, with thin water between them
        (Breakup; ClumpScale times smaller for a jet, which is a hand wide);
      * a jet pinches into beads as it flies, up to Neck cm at the thin places: an even tube is a glass pipe."""
    g = Graph(name)
    defaults = {key: (fall if waterfall else fountain) for key, fountain, fall in FLOW_DEFAULTS}

    def param(key):
        return g.scalar(key, defaults[key])

    g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, two_sided=True)
    try:
        g.settings(translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    except Exception:  # noqa: BLE001
        pass
    try:            # lumps and drops cross a pixel in a frame or two: the usual history averages them into an even veil
        g.settings(enable_responsive_aa=True)
    except Exception:  # noqa: BLE001
        pass
    tex = T("T_WaterStreaks") or T("T_Noise")
    wp = g.mul(g.node(unreal.MaterialExpressionWorldPosition), g.const(0.01))      # metres
    x, y, z = _mask(g, wp, "r"), _mask(g, wp, "g"), _mask(g, wp, "b")
    nrm = g.node(unreal.MaterialExpressionVertexNormalWS)
    ax = g.one_input(unreal.MaterialExpressionAbs, _mask(g, nrm, "r"))
    ay = g.one_input(unreal.MaterialExpressionAbs, _mask(g, nrm, "g"))
    az = g.one_input(unreal.MaterialExpressionAbs, _mask(g, nrm, "b"))
    t = g.node(unreal.MaterialExpressionTime)
    # ---- vertical faces: streaks along world Z
    flow = g.mul(t, param("FlowSpeed"))
    su = param("StreakScale")
    sv = g.op(unreal.MaterialExpressionDivide, su, param("StreakStretch"))
    v1 = g.mul(g.add(z, flow), sv)
    v2 = g.mul(g.add(z, g.mul(flow, g.const(1.37))), g.mul(sv, g.const(1.9)))

    def side(u):
        a = g.tex("", tex, S_LIN, _append(g, g.mul(u, su), v1), param=False)
        b = g.tex("", tex, S_LIN, _append(g, g.add(g.mul(u, g.mul(su, g.const(1.9))), g.const(0.37)), v2), param=False)
        return g.mul(g.add(a, b, "R", "B"), g.const(0.5))

    lateral = None
    if waterfall:
        # One sheet that leans out: seen from its side planes the threads of the two projections cross. They run along
        # the way it falls instead: Across.xy = the direction across the sheet, z = where its middle is on it (m).
        across = g.vector("Across", (1.0, 0.0, 0.0))
        lateral = g.sub(g.dot(g.append(x, y), g.mask(across, "rg", "")), g.mask(across, "b", ""))
        streak = side(lateral)
    else:
        s_yz, s_xz = side(y), side(x)    # faces facing +-X see the YZ plane, faces facing +-Y the XZ plane
        w_side = g.add(g.add(ax, ay), g.const(1e-4))
        streak = g.op(unreal.MaterialExpressionDivide, g.add(g.mul(s_yz, ax), g.mul(s_xz, ay)), w_side)
    # ---- flat faces: churning foam
    xy = g.mul(_append(g, x, y), param("FoamScale"))
    ft = g.mul(t, param("FoamSpeed"))
    p1 = g.node(unreal.MaterialExpressionPanner, speed_x=0.11, speed_y=0.07)
    g.link(xy, "", p1, "Coordinate")
    g.link(ft, "", p1, "Time")
    p2 = g.node(unreal.MaterialExpressionPanner, speed_x=-0.08, speed_y=0.12)
    g.link(g.mul(xy, g.const(1.7)), "", p2, "Coordinate")
    g.link(ft, "", p2, "Time")
    f1 = g.tex("", tex, S_LIN, p1, param=False)
    f2 = g.tex("", tex, S_LIN, p2, param=False)
    foam = g.mul(g.add(f1, f2, "G", "G"), g.const(0.5))
    w_top = g.one_input(unreal.MaterialExpressionSaturate, g.mul(g.sub(az, g.const(0.55)), g.const(5.0)))
    s = g.lerp(streak, foam, w_top)
    s01 = g.one_input(unreal.MaterialExpressionSaturate,
                      g.add(g.mul(g.sub(s, g.const(0.5)), param("Contrast")), g.const(0.5)))
    # ---- clumps: the threads again, a few of them across the whole sheet, falling with the slower streaks (x + y
    # serves both side projections)
    clump_uv = g.mul(_append(g, g.mul(g.add(x, y), g.const(0.09)), g.mul(g.add(z, flow), g.const(0.03))), param("ClumpScale"))
    clump = g.mask(g.tex("", tex, S_LIN, clump_uv, param=False), "b", "RGB")
    clump = g.sat(g.add(g.mul(g.sub(clump, g.const(0.5)), g.const(1.8)), g.const(0.6)))
    broken = g.mul(param("Breakup"), g.one_minus(w_top))
    if lateral is not None:
        # (the spouts of the hot springs share this material: narrower than a clump, they would pulse as a whole)
        broken = g.mul(broken, g.one_minus(g.sat(g.sub(g.one_input(unreal.MaterialExpressionAbs, lateral), g.const(15.0)))))
    full = g.lerp(g.const(1.0), clump, broken)
    s01 = g.mul(s01, full)
    fallen = None
    if lateral is not None:
        # Threads alone are combed hair. Water that falls this far tears into lumps of white, more of them the farther
        # it has fallen, and at the foot there is no clear water left. (sheet: not for the spouts, see above)
        sheet = g.one_minus(g.sat(g.sub(g.one_input(unreal.MaterialExpressionAbs, lateral), g.const(15.0))))
        fallen = g.one_minus(g.sat(g.div(g.sub(z, g.scalar("FootZ", 30.0)), g.scalar("FallHeight", 20.0))))
        fallen = g.mul(fallen, sheet)
        lump_tex, lump_ch, _ = _foam_texture()
        big = g.tex("", lump_tex, S_LIN, _append(g, g.mul(lateral, g.const(1.0 / 6.0)), g.mul(g.add(z, flow), g.const(1.0 / 13.0))), param=False)
        small = g.tex("", lump_tex, S_LIN, _append(g, g.add(g.mul(lateral, g.const(1.0 / 2.3)), g.const(0.3)),
                                                  g.mul(g.add(z, g.mul(flow, g.const(1.2))), g.const(1.0 / 6.0))), param=False)
        lumps = g.add(g.mul(big, g.const(0.6), lump_ch), g.mul(small, g.const(0.4), lump_ch))
        lumps = g.mul(_flood(g, g.lerp(g.const(0.45), g.const(0.85), fallen), lumps, g.const(2.0)), sheet)
        s01 = g.sat(g.add(g.mul(s01, g.lerp(g.const(1.0), g.const(0.55), sheet)), g.mul(lumps, g.const(0.65))))
    # ---- shading: thin water takes the colour of what is behind it, thick threads are white; reflections of water
    tint = g.vector("Tint", (0.85, 0.95, 1.0) if waterfall else (0.86, 0.95, 1.0))
    g.out(g.mul(tint, g.lerp(g.const(0.40), g.const(0.95), s01)), unreal.MaterialProperty.MP_BASE_COLOR)
    g.out(g.lerp(g.const(0.255), g.const(0.5), s01), unreal.MaterialProperty.MP_SPECULAR)
    s2 = g.mul(s01, s01)
    glint = g.mul(g.mul(s2, s2), param("Sparkle"))
    if mpc is not None:
        glint = g.mul(glint, g.one_minus(night_factor(g, mpc)))       # they are sunlight, not lamps
    g.out(g.mul(tint, glint), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    g.out(g.lerp(g.const(0.08), g.const(0.45), s01), unreal.MaterialProperty.MP_ROUGHNESS)
    thinnest = g.mul(param("Base"), full)
    if fallen is not None:
        thinnest = g.maxn(thinnest, g.mul(fallen, g.const(0.9)))
    op = g.mul(param("Opacity"), g.lerp(thinnest, g.const(1.0), s01))
    op = g.add(op, g.mul(g.node(unreal.MaterialExpressionFresnel, exponent=3.0), g.const(0.2)))
    if not waterfall:
        # flat foam: the vertex colour says how much there is (fountain.py foam_ring), and it tears towards its rims
        much = g.mask(g.node(unreal.MaterialExpressionVertexColor), "r")
        patch = g.mul(_flood(g, g.mul(much, g.const(0.85)), foam, g.const(2.2)), param("Opacity"))
        # (a mesh without vertex colours is white, exactly 1: the flat parts of sheets and jets keep their own opacity;
        # painted foam stays below, fountain.py THICKEST)
        plain = g.sat(g.mul(g.sub(much, g.const(0.98)), g.const(100.0)))
        op = g.lerp(op, g.lerp(patch, op, plain), w_top)
    if lateral is not None:
        # the sides fray into single threads instead of ending along a ruler (HalfWidth at the lip, wider below).
        # Water that is nowhere near the sheet (the spouts of the hot springs) has no sides.
        off = g.one_input(unreal.MaterialExpressionAbs, lateral)
        half = g.lerp(g.scalar("HalfWidthLow", 6.5), g.scalar("HalfWidth", 4.5),
                      g.sat(g.div(g.sub(z, g.scalar("FootZ", 30.0)), g.scalar("FallHeight", 20.0))))
        # (the lumps that fall there stick out, the thin places draw in)
        half = g.add(half, g.mul(g.sub(g.mask(big, "r" if lump_ch == "R" else "g", "RGB"), g.const(0.5)),
                                 g.lerp(g.const(0.8), g.const(3.6), fallen)))
        inside = g.sub(half, off)
        edge = g.sat(g.mul(g.sub(inside, g.mul(g.one_minus(s), g.const(2.6))), g.const(1.4)))
        edge = g.maxn(edge, g.sat(g.sub(off, g.mul(half, g.const(3.0)))))
        op = g.mul(op, g.lerp(edge, g.const(1.0), w_top))
    df = g.node(unreal.MaterialExpressionDepthFade, fade_distance_default=110.0 if waterfall else 25.0)
    g.link(g.one_input(unreal.MaterialExpressionSaturate, op), "", df, "Opacity")
    g.out(df, unreal.MaterialProperty.MP_OPACITY)
    # ---- wobble along the normal (a living surface, not a glass shell)
    phase = g.add(g.mul(t, g.const(1.3)), g.mul(g.add(g.add(x, y), z), g.const(0.8)))
    wob = g.mul(g.one_input(unreal.MaterialExpressionSine, phase), param("Wobble"))
    # (x + y as well: at the top of its arc a jet hardly changes height)
    run = g.add(g.add(z, flow), g.mul(g.add(x, y), g.const(0.7)))
    bead = g.mul(g.sin(g.mul(run, g.const(1.35))), g.sin(g.add(g.mul(run, g.const(0.83)), g.const(0.2))))
    wob = g.sub(wob, g.mul(g.add(g.mul(bead, g.const(0.5)), g.const(0.5)), param("Neck")))
    if fallen is not None:
        # the sheet heaves by up to 45 cm in lumps of some 4 m and 2 m that fall with it: no ruled outline
        run = g.add(z, flow)
        heave = g.add(g.mul(g.sin(g.add(g.mul(run, g.const(1.0 / 4.3)), g.mul(lateral, g.const(1.0 / 7.0)))), g.const(0.6)),
                      g.mul(g.sin(g.sub(g.mul(run, g.const(1.0 / 1.9)), g.mul(lateral, g.const(1.0 / 3.1)))), g.const(0.4)))
        wob = g.add(wob, g.mul(heave, g.mul(fallen, g.const(45.0))))
    g.out(g.mul(nrm, wob), unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)
    return g.finish()


def build_waterfall(mpc=None):
    """M_DA_Waterfall: see build_water_flow."""
    return build_water_flow("M_DA_Waterfall", waterfall=True, mpc=mpc)


def build_spray():
    """Droplets of ADAEmitter's Spray and Jet kinds: small bright specks, opacity from per-instance custom
    data 0. (M_DA_Smoke's 3 m depth fade would wipe out droplets a hand's width above the pool.)
    Glow = emissive strength: 0.35 for water droplets, raised by ADAEmitter for its fireflies."""
    g = Graph("M_DA_Spray")
    g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT)
    color = g.vector("Color", (0.92, 0.97, 1.0))
    g.out(color, unreal.MaterialProperty.MP_BASE_COLOR)
    g.out(g.mul(color, g.scalar("Glow", 0.35)), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    g.out(g.const(0.1), unreal.MaterialProperty.MP_ROUGHNESS)
    cd = g.node(unreal.MaterialExpressionPerInstanceCustomData, data_index=0)
    soft = g.one_input(unreal.MaterialExpressionOneMinus, g.node(unreal.MaterialExpressionFresnel, exponent=2.0))
    op = g.mul(cd, g.add(g.const(0.35), g.mul(soft, g.const(0.65))))
    df = g.node(unreal.MaterialExpressionDepthFade, fade_distance_default=8.0)
    g.link(op, "", df, "Opacity")
    g.out(df, unreal.MaterialProperty.MP_OPACITY)
    return g.finish()


SPRAY_LIFE = 0.17                 # how long a puff lives, in waves (1.4 s)


def build_surf_spray(mpc=None):
    """M_DA_SurfSpray - what a breaking crest throws up. SM_SurfSpray holds thousands of squares of 4 cm in the surf zone
    (terrain_mesh.surf_spray); when a crest passes one, it opens to a card that faces the camera, flies up, spreads and
    comes down, on the clock of M_DA_Water's breakers. Between two waves it has no size.
    UV0 = the corner of the card, UV1 = two random numbers per card."""
    g = Graph("M_DA_SurfSpray")
    _spray_settings(g)
    look = _Look(g)
    wp = g.node(unreal.MaterialExpressionWorldPosition)
    try:
        wp.set_editor_property("world_position_shader_offset",
                               unreal.WorldPositionIncludedOffsets.WPOS_EXCLUDE_ALL_SHADER_OFFSETS)
    except Exception:  # noqa: BLE001
        pass
    xy, time, mirror = g.mask(wp, "rg"), g.node(unreal.MaterialExpressionTime), g.scalar("MirrorY", 0.0)
    corner = g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=0)
    luck = g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=1)
    luck_a, luck_b = g.mask(luck, "r"), g.mask(luck, "g")
    iuv = g.add(g.mul(xy, g.const(1.0 / ISLAND_SIZE_CM)), g.const(-ISLAND_MIN_CM / ISLAND_SIZE_CM))
    iuv = g.append(g.mask(iuv, "r"), g.lerp(g.mask(iuv, "g"), g.one_minus(g.mask(iuv, "g")), mirror))
    shore_tex, mask_tex = T("T_WaterShore"), T("T_WaveMask")
    color, opacity, surf_height = g.vector("Color", (0.93, 0.97, 1.0)), g.scalar("Opacity", 0.8), g.scalar("SurfHeight", SURF_HEIGHT)
    if shore_tex is None or mask_tex is None:           # nothing says where the waves are: no spray
        g.out(g.const(0.0), unreal.MaterialProperty.MP_OPACITY)
        return g.finish()
    stand = g.mask(_sample_level0(g.tex("", mask_tex, S_MSK, iuv, param=False, clamp=True)), "b", "RGB")
    out, x, size = _surf_wave(g, look, shore_tex, iuv, xy, time, stand, mirror)
    # a puff is born a little before or after the crest itself
    since = g.one_input(unreal.MaterialExpressionFrac, g.add(x, g.mul(luck_b, g.const(0.05))))
    age = g.div(since, g.const(SPRAY_LIFE))             # 0 .. 1 while it lives
    left = g.sat(g.one_minus(age))
    strong = g.sat(g.mul(g.sub(size, g.lerp(g.const(0.36), g.const(0.62), luck_a)), g.const(4.0)))
    alive = g.mul(strong, g.sat(g.mul(left, g.const(50.0))))
    # ---- where it is: thrown up from the crest, carried on towards the beach by its speed, falling behind it
    up = _surf_height(g, look, g.const(0.0), size, surf_height)
    hop = g.mul(g.mul(g.mul(age, left), g.const(4.0)), g.lerp(g.const(4.0), g.const(55.0), g.mul(luck_b, luck_b)))
    rise = g.add(g.mul(up, g.lerp(g.const(0.9), g.const(0.35), g.sat(age))), hop)
    drift = g.mul(out, g.mul(g.sat(age), g.const(-150.0)))
    wide = g.mul(g.mul(g.lerp(g.const(60.0), g.const(150.0), luck_a), g.add(g.const(0.6), g.sat(age))), alive)
    g.out(g.add(_spray_card(g, wp, corner, wide), g.mul(g.append(drift, rise), alive)), unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)
    _spray_look(g, mpc, color, opacity, corner, g.mul(luck, g.const(7.3)), age, left)
    return g.finish()


def _spray_card(g, wp, corner, wide):
    """The offset that opens a 4 cm square at wp into a card `wide` cm across that faces the camera."""
    # (from the vertex to the camera: CameraVectorWS is for the pixel shader)
    to_eye = g.one_input(unreal.MaterialExpressionNormalize, g.sub(g.node(unreal.MaterialExpressionCameraPositionWS), wp))
    right = g.one_input(unreal.MaterialExpressionNormalize, g.op(unreal.MaterialExpressionCrossProduct, g.const3((0.0, 0.0, 1.0)), to_eye))
    top = g.op(unreal.MaterialExpressionCrossProduct, to_eye, right)
    at = g.sub(corner, g.const(0.5))
    return g.add(g.mul(right, g.mul(g.mask(at, "r"), wide)), g.mul(top, g.mul(g.mask(at, "g"), g.mul(wide, g.const(0.6)))))


def _spray_look(g, mpc, color, opacity, corner, place, age, left):
    """A wet haze with drops in it, torn more the longer it flies. place: where in the foam's picture this puff is cut from."""
    g.out(color, unreal.MaterialProperty.MP_BASE_COLOR)
    glow = g.const(0.06)
    if mpc is not None:
        glow = g.mul(glow, g.one_minus(night_factor(g, mpc)))
    g.out(g.mul(color, glow), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    g.out(g.const(0.5), unreal.MaterialProperty.MP_ROUGHNESS)
    tex, blob, lace = _foam_texture()
    big = g.tex("", tex, S_LIN, g.add(g.mul(corner, g.const(0.45)), place), param=False)
    small = g.tex("", tex, S_LIN, g.add(g.mul(corner, g.const(1.3)), g.mul(place, g.const(1.7))), param=False)
    grain = g.add(g.add(g.mul(g.mask(big, blob.lower(), "RGB"), g.const(0.35)), g.mul(g.mask(small, lace.lower(), "RGB"), g.const(0.4))),
                  g.mul(g.mask(small, "b", "RGB"), g.const(0.25)))
    # the edge is where the grain runs out, not a circle: less of it is left away from the middle and later in the flight
    at = g.sub(corner, g.const(0.5))
    away = g.mul(g.dot(at, at), g.const(4.0))                                          # 1 at the sides of the card
    need = g.add(g.add(g.const(0.24), g.mul(away, g.const(0.50))), g.mul(g.sat(age), g.const(0.22)))
    thick = g.sat(g.mul(g.sub(grain, need), g.const(3.2)))
    op = g.mul(g.mul(thick, g.sat(g.mul(g.one_minus(away), g.const(3.0)))), g.mul(g.sat(g.mul(age, g.const(9.0))), g.sat(g.mul(left, g.const(2.0)))))
    df = g.node(unreal.MaterialExpressionDepthFade, fade_distance_default=20.0)
    g.link(g.mul(op, opacity), "", df, "Opacity")
    g.out(df, unreal.MaterialProperty.MP_OPACITY)


def _spray_settings(g):
    g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, two_sided=True)
    try:
        g.settings(translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    except Exception:  # noqa: BLE001
        pass
    # lit from above like the foam it comes from, whichever way the card faces (without a direction the light is mostly
    # what the sand throws back, and white water was brown)
    g.settings(tangent_space_normal=False)
    g.out(g.const3((0.0, 0.0, 1.0)), unreal.MaterialProperty.MP_NORMAL)


def build_rapid_spray(mpc=None):
    """M_DA_RapidSpray - drops thrown up by the white water of a river. SM_RapidSpray holds small squares on its crests and
    round its boulders (terrain_mesh.rapid_spray); each throws a puff again and again, now a high one and now none, that
    flies up, is carried downstream and falls back. UV0 = the corner of the card, UV1 = (way of the current, random)."""
    g = Graph("M_DA_RapidSpray")
    _spray_settings(g)
    wp = g.node(unreal.MaterialExpressionWorldPosition)
    try:
        wp.set_editor_property("world_position_shader_offset",
                               unreal.WorldPositionIncludedOffsets.WPOS_EXCLUDE_ALL_SHADER_OFFSETS)
    except Exception:  # noqa: BLE001
        pass
    time, mirror = g.node(unreal.MaterialExpressionTime), g.scalar("MirrorY", 0.0)
    corner = g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=0)
    seed = g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=1)
    way, luck = g.mask(seed, "r"), g.mask(seed, "g")
    stream = g.append(g.append(g.cos(way), g.mul(g.sin(way), g.sub(g.const(1.0), g.mul(mirror, g.const(2.0))))), g.const(0.0))
    # one puff after the other, 0.5 .. 0.9 s each; its number decides how strong it is
    turns = g.add(g.div(time, g.lerp(g.const(0.5), g.const(0.9), luck)), g.mul(luck, g.const(61.0)))
    age = g.one_input(unreal.MaterialExpressionFrac, turns)
    number = g.sub(turns, age)
    dice = g.one_input(unreal.MaterialExpressionFrac, g.add(g.mul(number, g.const(0.618)), g.mul(luck, g.const(7.3))))
    strong = g.sat(g.mul(g.sub(dice, g.const(0.45)), g.const(1.82)))                    # nearly half of them stay down
    alive = g.sat(g.mul(strong, g.const(20.0)))
    left = g.one_minus(age)
    hop = g.lerp(g.const(5.0), g.scalar("Height", 42.0), g.mul(strong, strong))
    rise = g.mul(g.mul(g.mul(age, left), g.const(4.0)), hop)
    flight = g.add(g.mul(stream, g.mul(age, g.scalar("Carried", 75.0))), g.append(g.append(g.const(0.0), g.const(0.0)), rise))
    wide = g.mul(g.mul(g.lerp(g.const(20.0), g.const(62.0), strong), g.add(g.const(0.55), g.mul(age, g.const(0.6)))), alive)
    g.out(g.add(_spray_card(g, wp, corner, wide), g.mul(flight, alive)), unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)
    place = g.append(g.mul(luck, g.const(7.3)), g.mul(dice, g.const(3.1)))
    _spray_look(g, mpc, g.vector("Color", (0.93, 0.97, 1.0)), g.scalar("Opacity", 0.7), corner, place, age, left)
    return g.finish()


def build_wet_falls(mpc=None):
    """M_DA_WetFalls - the same over everything round the foot of the falls: the spray soaks rock and bank metres high
    and dries out gradually."""
    return build_wet_stone(name="M_DA_WetFalls", reach=520.0, uneven=520.0, soft=380.0, strength=0.55, under=0.0)


def build_wet_stone(mpc=None, name="M_DA_WetStone", reach=24.0, uneven=26.0, soft=7.0, strength=0.62, under=1.0):
    """M_DA_WetStone - what the water leaves on a boulder or a pier: a decal laid over it from above, whatever its own
    material is. The decal's middle stands at the height of the water (Data/wet_stones.json): below it and up to an
    uneven line a hand or two above it the stone is dark and glossy, above that it is dry."""
    g = Graph(name)
    g.settings(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, material_domain=unreal.MaterialDomain.MD_DEFERRED_DECAL)
    wp = g.node(unreal.MaterialExpressionWorldPosition)
    over = g.mask(g.sub(wp, g.node(unreal.MaterialExpressionObjectPositionWS)), "b")            # cm above the water
    fray = g.sub(g.mask(_patches(g, g.mask(wp, "rg"), 420.0), "r", "RGB"), g.const(0.5))
    top = g.add(g.scalar("Reach", reach), g.mul(fray, g.scalar("Uneven", uneven)))
    wet = g.sat(g.div(g.sub(top, over), g.scalar("Soft", soft)))
    # (spray soaks what stands in the air; the stones in the pool have their own wet already, and twice was black)
    wet = g.mul(wet, g.maxn(g.scalar("UnderWater", under), g.sat(g.add(g.mul(over, g.const(1.0 / 30.0)), g.const(1.0)))))
    # gone before the sides of the box, or the ground round the stone shows its square
    at = g.sub(g.node(unreal.MaterialExpressionTextureCoordinate), g.const(0.5))
    wet = g.mul(wet, g.sat(g.mul(g.sub(g.const(1.0), g.mul(g.dot(at, at), g.const(4.0))), g.const(3.0))))
    g.out(g.vector("Color", (0.020, 0.018, 0.014)), unreal.MaterialProperty.MP_BASE_COLOR)
    g.out(g.scalar("Roughness", 0.12), unreal.MaterialProperty.MP_ROUGHNESS)
    g.out(g.const(0.4), unreal.MaterialProperty.MP_SPECULAR)
    g.out(g.mul(wet, g.scalar("Strength", strength)), unreal.MaterialProperty.MP_OPACITY)
    return g.finish()


def build_pbr(name, foliage=False, holes=True):
    """Textured PBR master for third-party assets (CC0 packs): BaseTex*Tint, NormalTex, ORM-style mask. holes: leaves are cut
    out by the texture's alpha; those that are modelled are not, and then the graphics card need not ask it pixel by pixel."""
    g = Graph(name)
    if foliage and holes:
        g.settings(blend_mode=unreal.BlendMode.BLEND_MASKED)
    uv = g.node(unreal.MaterialExpressionTextureCoordinate)
    base = g.tex("BaseTex", T("T_White"), S_COL, uv)
    color = g.mul(base, g.vector("Tint", (1, 1, 1)), "RGB", "")
    if foliage:
        _plant(g, color)
    else:
        g.out(color, unreal.MaterialProperty.MP_BASE_COLOR)
    nrm = g.tex("NormalTex", T("T_FlatNormal"), S_NRM, uv)
    g.out(nrm, unreal.MaterialProperty.MP_NORMAL, "RGB")
    orm = g.tex("ORMTex", T("T_DefaultMask"), S_MSK, uv)
    use = g.scalar("UseORM", 0.0)
    rough_tex = g.node(unreal.MaterialExpressionDotProduct)
    g.link(orm, "RGB", rough_tex, "A")
    g.link(g.vector("RoughChannel", (0, 1, 0)), "", rough_tex, "B")
    metal_tex = g.node(unreal.MaterialExpressionDotProduct)
    g.link(orm, "RGB", metal_tex, "A")
    g.link(g.vector("MetalChannel", (0, 0, 1)), "", metal_tex, "B")
    rough = g.lerp(g.scalar("Roughness", 0.8), rough_tex, use)
    metal = g.lerp(g.scalar("Metallic", 0.0), g.mul(metal_tex, g.scalar("MetalScale", 1.0)), use)
    g.out(rough, unreal.MaterialProperty.MP_ROUGHNESS)
    g.out(metal, unreal.MaterialProperty.MP_METALLIC)
    if foliage and holes:
        g.out(base, unreal.MaterialProperty.MP_OPACITY_MASK, "A")
        try:
            g.settings(opacity_mask_clip_value=0.4)
        except Exception:  # noqa: BLE001
            pass
    return g.finish()


def build_toon(name, mpc, masked=False, holes=True):
    """Anime cast shading: lit base colour plus an emissive 'fill' of the same colour, which flattens the
    shadow side the way cel shading does. The fill fades at night (MPC NightFactor) so nobody glows.
    masked: thin things, seen from both sides and cut out by their texture's alpha - unless it has no holes."""
    g = Graph(name)
    if masked:
        g.settings(blend_mode=unreal.BlendMode.BLEND_MASKED if holes else unreal.BlendMode.BLEND_OPAQUE, two_sided=True)
    uv = g.node(unreal.MaterialExpressionTextureCoordinate)
    base = g.tex("BaseTex", T("T_White"), S_COL, uv)
    col = g.mul(base, g.vector("Tint", (1, 1, 1)), "RGB", "")
    # optional tiling detail (planks, tiles, tatami weave) for interior surfaces; off (0) for the cast
    det = g.tex("DetailTex", T("T_Grunge_D"), S_LIN, g.mul(uv, g.scalar("Tiling", 1.0)))
    detail = g.lerp(g.const(1.0), g.mul(det, g.const(2.0), "R"), g.scalar("DetailStrength", 0.0))
    col = g.mul(col, detail)
    g.out(col, unreal.MaterialProperty.MP_BASE_COLOR)
    day = g.sub(g.const(1.0), g.mul(night_factor(g, mpc), g.const(0.75)))
    g.out(g.mul(g.mul(col, g.scalar("Fill", 0.45)), day), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    g.out(g.scalar("Roughness", 0.85), unreal.MaterialProperty.MP_ROUGHNESS)
    g.out(g.const(0.15), unreal.MaterialProperty.MP_SPECULAR)
    if masked and holes:
        g.out(base, unreal.MaterialProperty.MP_OPACITY_MASK, "A")
        try:
            g.settings(opacity_mask_clip_value=0.5)
        except Exception:  # noqa: BLE001
            pass
    # morph targets: the cast faces blink / lip-sync through morphs; without the usage flag a cooked build
    # has no morph permutation of the material (the editor only patches it in for the running session)
    g.settings(used_with_skeletal_mesh=True, used_with_morph_targets=True)
    return g.finish()


def build_outline(mpc):
    """Ink line: unlit, one-sided (the inverted hull only shows around the silhouette)."""
    g = Graph("M_DA_Outline")
    g.settings(shading_model=unreal.MaterialShadingModel.MSM_UNLIT, used_with_skeletal_mesh=True,
               used_with_morph_targets=True)
    day = g.sub(g.const(1.0), g.mul(night_factor(g, mpc), g.const(0.5)))
    g.out(g.mul(g.vector("Tint", (0.09, 0.06, 0.07)), day), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    return g.finish()


def _smooth_band(g, x, lo, hi):
    """saturate((x - lo) / (hi - lo)): a linear step from lo to hi (hi < lo flips it)."""
    return g.one_input(unreal.MaterialExpressionSaturate, g.mul(g.sub(x, g.const(lo)), g.const(1.0 / (hi - lo))))


# Roughness written by M_DA_Cel -> shadow colour in PP_DA_Cel, linear in between: cloth falls into a cool shadow, skin
# and light hair into a warm one, eyes and mouth keep their colour (the classes of Tools/dai/anime/cel.py)
SHADOW_COOL, SHADOW_WARM, SHADOW_NONE = 0.5, 0.75, 1.0
SHADOW_COLORS = {"cool": (0.66, 0.67, 0.84), "warm": (0.95, 0.72, 0.67)}


def shadow_tone(spec):
    """The ShadowTone of a cel material from its exported shadow multiplier (cast.json "shadow")."""
    if spec.get("cel") == "flat":
        return SHADOW_NONE
    sh = spec.get("shadow") or SHADOW_COLORS["cool"]
    warmth = [c[0] - c[2] for c in (SHADOW_COLORS["cool"], sh, SHADOW_COLORS["warm"])]
    k = min(1.0, max(0.0, (warmth[1] - warmth[0]) / (warmth[2] - warmth[0])))
    return SHADOW_COOL + (SHADOW_WARM - SHADOW_COOL) * k


# The outfits' answer to the light, by the gloss code in their texture's alpha (= cel.GLOSS_CODE / cel.GLOSS)
GLOSS_CODE = 0.85
GLOSS = dict(nh=(0.900, 0.955), soft=0.012, strength=1.35, metal=(0.70, 0.95), ground=0.62, sky=1.34, horizon=(-0.08, 0.30), rim=1.6)


def build_cel(name, mpc, masked=False):
    """Anime cast master (see the module docstring and Tools/dai/anime/cel.py)."""
    g = Graph(name)
    if masked:
        g.settings(blend_mode=unreal.BlendMode.BLEND_MASKED, two_sided=True)
    uv = g.node(unreal.MaterialExpressionTextureCoordinate)
    base = g.tex("BaseTex", T("T_White"), S_COL, uv)
    col = g.mul(base, g.vector("Tint", (1, 1, 1)), "RGB", "")
    n = g.node(unreal.MaterialExpressionVertexNormalWS)
    v = g.node(unreal.MaterialExpressionCameraVectorWS)
    ndv = g.op(unreal.MaterialExpressionDotProduct, n, v)
    gloss = None
    if not masked:                                      # (there alpha is the cut-out)
        gloss = g.mul(g.sat(g.mul(g.sub(g.const(1.0), base, "", "A"), g.const(1.0 / GLOSS_CODE))), g.scalar("Gloss", 0.0))
        metal = _smooth_band(g, gloss, *GLOSS["metal"])
        # metal mirrors the ground below the horizon and the sky above it: the z of the reflected view vector
        up = g.sub(g.mul(g.mul(ndv, g.const(2.0)), g.mask(n, "b")), g.mask(v, "b"))
        mirror = g.lerp(g.const(GLOSS["ground"]), g.const(GLOSS["sky"]), _smooth_band(g, up, *GLOSS["horizon"]))
        col = g.mul(col, g.lerp(g.const(1.0), mirror, metal))
    g.out(col, unreal.MaterialProperty.MP_BASE_COLOR)
    g.out(g.const(0.0), unreal.MaterialProperty.MP_SPECULAR)
    # nothing here is glossy (specular 0), so the roughness channel is free: it tells PP_DA_Cel which shadow this
    # surface falls into (shadow_tone). It never goes below 0.5, where Lumen would start tracing reflections for it
    g.out(g.scalar("ShadowTone", SHADOW_COOL), unreal.MaterialProperty.MP_ROUGHNESS)
    g.out(g.const(0.0), unreal.MaterialProperty.MP_METALLIC)
    key = g.node(unreal.MaterialExpressionCollectionParameter, collection=mpc, parameter_name="SunDirection")
    key_dir = g.one_input(unreal.MaterialExpressionComponentMask, key, "", r=True, g=True, b=True, a=False)
    key_w = g.one_input(unreal.MaterialExpressionComponentMask, key, "", r=False, g=False, b=False, a=True)
    ndl = g.op(unreal.MaterialExpressionDotProduct, n, key_dir)
    # lit side of the half-Lambert ramp (the post process does the actual banding with real shadows)
    lit = _smooth_band(g, g.add(g.mul(ndl, g.const(0.5)), g.const(0.5)), 0.40, 0.55)
    day = g.sub(g.const(1.0), g.mul(night_factor(g, mpc), g.const(0.7)))
    # rim: thin bright edge on the silhouette, on the side the key light comes from
    edge = _smooth_band(g, ndv, 0.32, 0.20)
    side = _smooth_band(g, g.op(unreal.MaterialExpressionDotProduct, key_dir, g.mul(v, g.const(-1.0))), -0.6, 0.2)
    rim = g.mul(g.mul(edge, side), g.scalar("Rim", 0.18))
    if gloss is not None:
        rim = g.mul(rim, g.add(g.const(1.0), g.mul(gloss, g.const(GLOSS["rim"]))))
    rim_col = g.lerp(col, g.const3((1.0, 0.98, 0.95)), g.const(0.55))
    emissive = g.mul(rim_col, rim)
    # angel ring on hair: annulus of N.H (cel.RING_NH)
    h = g.one_input(unreal.MaterialExpressionNormalize, g.add(v, key_dir))
    nh = g.op(unreal.MaterialExpressionDotProduct, n, h)
    ring = g.mul(_smooth_band(g, nh, 0.785, 0.80), _smooth_band(g, nh, 0.875, 0.86))
    ring = g.mul(g.mul(ring, lit), g.scalar("HairSpec", 0.0))
    emissive = g.add(emissive, g.mul(g.const3((1.0, 0.97, 0.92)), g.mul(ring, g.const(2.0))))
    if gloss is not None:
        # the drawn highlight on leather and metal: a hard step of N.H, narrower and stronger the shinier the surface
        lo = g.lerp(g.const(GLOSS["nh"][0]), g.const(GLOSS["nh"][1]), gloss)
        hot = g.sat(g.mul(g.sub(nh, lo), g.const(1.0 / GLOSS["soft"])))
        hot = g.mul(g.mul(hot, lit), g.mul(g.mul(gloss, gloss), g.const(GLOSS["strength"])))
        emissive = g.add(emissive, g.mul(g.lerp(col, g.const3((1.0, 0.97, 0.92)), g.const(0.45)), hot))
    # a little self-illumination so the shadow side never goes muddy (anime shadows are a colour, not black)
    emissive = g.add(emissive, g.mul(col, g.scalar("Fill", 0.08)))
    g.out(g.mul(g.mul(emissive, day), key_w), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    if masked:
        g.out(base, unreal.MaterialProperty.MP_OPACITY_MASK, "A")
        try:
            g.settings(opacity_mask_clip_value=0.5)
        except Exception:  # noqa: BLE001
            pass
    # morph targets: the cast faces blink / lip-sync through morphs; without the usage flag a cooked build
    # has no morph permutation of the material (the editor only patches it in for the running session)
    g.settings(used_with_skeletal_mesh=True, used_with_morph_targets=True)
    return g.finish()


def build_cel_post(name="PP_DA_Cel"):
    """Stencil-masked cel banding of the cast's lighting (the module docstring)."""
    g = Graph(name)
    g.settings(material_domain=unreal.MaterialDomain.MD_POST_PROCESS)
    try:
        g.settings(blendable_location=unreal.BlendableLocation.BL_SCENE_COLOR_BEFORE_DOF)
    except Exception:  # noqa: BLE001 - older enum spelling
        g.settings(blendable_location=unreal.BlendableLocation.BL_BEFORE_TONEMAPPING)

    def scene(tid):
        return g.node(unreal.MaterialExpressionSceneTexture, scene_texture_id=tid)
    sc = g.one_input(unreal.MaterialExpressionComponentMask, scene(unreal.SceneTextureId.PPI_POST_PROCESS_INPUT0), "Color",
                     r=True, g=True, b=True, a=False)
    dif = g.one_input(unreal.MaterialExpressionComponentMask, scene(unreal.SceneTextureId.PPI_DIFFUSE_COLOR), "Color",
                      r=True, g=True, b=True, a=False)
    stencil = scene(unreal.SceneTextureId.PPI_CUSTOM_STENCIL)
    luma = g.const3((0.3, 0.59, 0.11))
    dif_l = g.op(unreal.MaterialExpressionDotProduct, dif, luma)
    # light arriving at the pixel (colour) = scene colour / albedo
    light = g.op(unreal.MaterialExpressionDivide, sc, g.op(unreal.MaterialExpressionMax, dif, g.const(0.03)))
    lum = g.op(unreal.MaterialExpressionMax, g.op(unreal.MaterialExpressionDotProduct, light, luma), g.const(1e-4))
    hue = g.lerp(g.const3((1, 1, 1)), g.op(unreal.MaterialExpressionDivide, light, lum), g.const(0.6))
    exposure = g.node(unreal.MaterialExpressionEyeAdaptation)
    lum_e = g.mul(lum, exposure)                    # display-referred light level (~1 = fully lit)
    thr, soft = g.scalar("Threshold", 0.42), g.scalar("Softness", 0.06)
    lit = g.one_input(unreal.MaterialExpressionSaturate,
                      g.add(g.op(unreal.MaterialExpressionDivide, g.sub(lum_e, thr), soft), g.const(0.5)))
    lit_level = g.scalar("LitLevel", 1.0)
    # lit band: flat, but brighter-than-lit highlights (rim, hair ring, a lamp right next to them) survive
    lit_v = g.add(lit_level, g.mul(g.op(unreal.MaterialExpressionMax, g.sub(lum_e, lit_level), g.const(0.0)), g.const(0.6)))
    shadow_v = g.lerp(g.scalar("ShadowLevel", 0.52), lum_e, g.const(0.2))
    # shadow colour: more saturated and a touch cooler than the albedo (cel shading's coloured shadows)
    sat = g.op(unreal.MaterialExpressionDivide, dif, g.op(unreal.MaterialExpressionMax, dif_l, g.const(1e-3)))
    # ... in the tone the surface asks for through its roughness (SHADOW_*): both colours keep their own brightness
    # relative to the cool one's, so ShadowLevel stays the level of shaded cloth and skin comes out lighter and warmer
    tone = g.one_input(unreal.MaterialExpressionComponentMask, scene(unreal.SceneTextureId.PPI_ROUGHNESS), "Color",
                       r=True, g=False, b=False, a=False)
    ref = sum(a * b for a, b in zip(SHADOW_COLORS["cool"], (0.3, 0.59, 0.11)))
    cool, warm = (g.const3(tuple(c / ref for c in SHADOW_COLORS[k])) for k in ("cool", "warm"))
    shadow_col = g.lerp(cool, warm, _smooth_band(g, tone, SHADOW_COOL, SHADOW_WARM))
    shadow_tint = g.mul(g.lerp(g.const3((1, 1, 1)), sat, g.scalar("ShadowSaturation", 0.35)), shadow_col)
    unshaded = _smooth_band(g, tone, 0.80, 0.95)
    lit = g.op(unreal.MaterialExpressionMax, lit, g.mul(unshaded, g.scalar("FlatLit", 0.7)))
    tint = g.lerp(shadow_tint, g.const3((1, 1, 1)), lit)
    band = g.op(unreal.MaterialExpressionDivide, g.lerp(shadow_v, lit_v, lit), g.op(unreal.MaterialExpressionMax, exposure, g.const(1e-4)))
    cel = g.mul(g.mul(g.mul(dif, hue), band), tint)
    # only the cast (stencil 1) and only lit surfaces with an albedo (the unlit ink outline keeps its colour)
    st = g.one_input(unreal.MaterialExpressionComponentMask, stencil, "Color", r=True, g=False, b=False, a=False)
    is_cast = g.one_input(unreal.MaterialExpressionSaturate,
                          g.sub(g.const(1.0), g.one_input(unreal.MaterialExpressionAbs, g.sub(st, g.const(1.0)))))
    has_albedo = _smooth_band(g, dif_l, 0.01, 0.03)
    # ... and only where the student is what one sees there: the stencil also marks him behind a wall or under water,
    # and a swimmer's body shone white through the surface
    front, own = (g.one_input(unreal.MaterialExpressionComponentMask, scene(tid), "Color", r=True, g=False, b=False, a=False)
                  for tid in (unreal.SceneTextureId.PPI_SCENE_DEPTH, unreal.SceneTextureId.PPI_CUSTOM_DEPTH))
    slack = g.add(g.mul(front, g.const(0.004)), g.const(2.0))
    in_front = g.one_input(unreal.MaterialExpressionSaturate,
                           g.add(g.op(unreal.MaterialExpressionDivide, g.sub(front, own), slack), g.const(2.0)))
    k = g.mul(g.mul(g.mul(is_cast, in_front), has_albedo), g.scalar("Strength", 1.0))
    g.out(g.lerp(sc, cel, k), unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.layout_material_expressions(g.mat)
    MEL.recompile_material(g.mat)
    unreal.EditorAssetLibrary.save_loaded_asset(g.mat)
    return g.mat


TERRAIN_LAYERS = [
    # layer, splat (texture, channel) - Grass is the base layer (weight = whatever the others leave)
    ("Grass", None),
    ("ForestFloor", ("B", "G")),
    ("Sand", ("A", "R")),
    ("WetSand", ("B", "B")),
    ("Ash", ("B", "R")),
    ("Rock", ("A", "G")),
    ("Dirt", ("A", "B")),
    ("Paving", ("A", "A")),
]


# How each layer takes over from what lies under it (M_DA_Terrain, M_DA_Road): (height influence k, softness s).
# With a = saturate((2 w - 1 + (h - h_below) k) / s + 0.5) and s <= 2 (1 - k), a layer is exactly absent at
# weight 0 and exactly complete at weight 1; in between its own relief decides where it shows first - tufts,
# stones and ridges break through, joints and hollows fill last - so no two grounds ever cross-fade. a then goes
# through a smoothstep, so it neither starts nor ends with a kink. The loose grounds use (nearly) the widest
# softness their k allows; only the paving, whose stones have edges of their own, stays crisp.
# (Tools/dai/render.py LAYER_BLEND is the same table for the previews.)
LAYER_BLEND = {
    "ForestFloor": (0.5, 1.0), "Sand": (0.45, 1.1), "WetSand": (0.35, 1.3), "Ash": (0.45, 1.1),
    "Rock": (0.55, 0.9), "Dirt": (0.5, 0.95), "Paving": (0.3, 0.45),
}
BLEND_NOISE = 0.5      # how far the break-up noise shifts a transition (never where a weight is 0 or 1)


def _smooth01(g, x):
    """x * x * (3 - 2 x) of a node in 0..1: a ramp without kinks at its ends."""
    return g.mul(g.mul(x, x), g.sub(g.const(3.0), g.mul(x, g.const(2.0))))


def _height_blend(g, weight, height, below, name, noise=None):
    """Blend factor of a layer over the surface below it (see LAYER_BLEND)."""
    k, soft = LAYER_BLEND[name]
    w = g.sat(weight)
    if noise is not None:
        # w + (n - 0.5) B 4 w (1 - w): shifts the edge, leaves pure areas pure
        bell = g.mul(g.mul(w, g.one_minus(w)), g.const(4.0 * BLEND_NOISE))
        w = g.sat(g.add(w, g.mul(g.sub(noise, g.const(0.5)), bell)))
    rel = g.mul(g.sub(height, below), g.scalar(f"{name}BlendHeight", k))
    x = g.add(g.sub(g.mul(w, g.const(2.0)), g.const(1.0)), rel)
    return _smooth01(g, g.sat(g.add(g.div(x, g.scalar(f"{name}BlendSoft", min(soft, 2.0 * (1.0 - k)))), g.const(0.5))))


def _layer_shares(g, weights):
    """Splat weights -> what each layer covers of what lies under it: w / (1 - the weights of the layers over
    it). The layers are laid one over the other, so with the plain weights a spot that is half rock and half
    forest floor would still show a quarter of the grass at the very bottom: a green line along every edge
    between two other grounds. weights: {layer: splat weight 0..1}. Returns ({layer: node}, what is left for Grass)."""
    shares, rest = {}, None
    for name, splat in reversed(TERRAIN_LAYERS):
        if splat is None or name not in weights:
            continue
        w = weights[name]
        # (nothing left for it = the layers above hide it: what the 8-bit remainder says there does not matter)
        shares[name] = w if rest is None else g.sat(g.div(w, g.maxn(rest, g.const(0.02))))
        rest = g.sub(rest if rest is not None else g.const(1.0), w)
    return shares, g.sat(rest)


# Layers that lie on steep ground: also projected from the side (_cliff_layer), or a cliff would show the
# texture smeared down its face.
CLIFF_LAYERS = {"Rock"}
UNSEEN = 0.001            # a share of a pixel (a layer, a side of a cliff) too small to read textures for
CLIFF_VARIATION_TILES = 0.17      # repeats of the brightness noise on a cliff per repeat of its texture


def _terrain_frame(g, sign):
    """The terrain's tangent frame on whatever mesh is being drawn: (normal, tangent = world +X laid into the
    surface, bitangent = the direction v grows in). sign: +1 / -1 node, the sign of dv/dy."""
    vn = g.node(unreal.MaterialExpressionVertexNormalWS)
    x_axis = g.const3((1, 0, 0))
    tangent = g.one_input(unreal.MaterialExpressionNormalize, g.sub(x_axis, g.mul(vn, g.dot(vn, x_axis))))
    bitangent = g.mul(g.op(unreal.MaterialExpressionCrossProduct, vn, tangent), sign)
    return vn, tangent, bitangent


def _cliff_layer(g, name, color, normal, tiles, tint, world_m, frame, when):
    """Triplanar version of a layer: `color` / `normal` (its samples from above) blended with the same textures
    projected along world X and Y by the direction the ground faces. Level ground gets the top projection
    alone. Relief and roughness stay those of the top projection. when: > 0 where the layer shows at all. Returns (color, normal) with the side
    projections' relief turned into the terrain's tangent frame."""
    vn, tangent, bitangent = frame
    # weights: the 4th power of the ground normal's components, scaled to add up to 1
    sq = g.mul(vn, vn)
    p = g.mul(sq, sq)
    w = g.div(p, g.maxn(g.dot(p, g.const3((1, 1, 1))), g.const(1e-4)))
    wx, wy, wz = g.mask(w, "r"), g.mask(w, "g"), g.mask(w, "b")
    pos = g.mul(g.node(unreal.MaterialExpressionWorldPosition), g.const(1.0 / (world_m * 100.0)))
    pos = g.mul(pos, tiles)                                           # texture repeats, like the top projection
    x, y, down = g.mask(pos, "r"), g.mask(pos, "g"), g.mul(g.mask(pos, "b"), g.const(-1.0))
    # broad patches of light and dark over a face (a texture repeats every few metres up and along it)
    steep = g.mul(g.sat(when), g.sub(g.one_minus(wz), g.const(UNSEEN)))
    broad, = g.reads(steep, g.mul(g.append(g.add(x, y), down), g.const(CLIFF_VARIATION_TILES)), [("", T("T_Noise"), S_LIN)])
    shade = g.lerp(g.const(1.0), g.lerp(g.const(0.76), g.const(1.24), g.mask(broad, "r")), g.one_minus(wz))
    col = g.mul(color, wz)
    nz = g.mul(g.mask(normal, "b"), wz)
    nxy = g.mul(g.mask(normal, "rg"), wz)
    zero = g.const(0.0)
    for u, weight, facing_x in ((y, wx, True), (x, wy, False)):
        suv = g.append(u, down)
        c, n = g.reads(g.mul(g.sat(when), g.sub(weight, g.const(UNSEEN))), suv,
                       [("", T(f"T_Terrain_{name}_BC"), S_COL), ("", T(f"T_Terrain_{name}_N"), S_NRM)])
        c = g.mul(g.mask(c, "rgb"), tint)
        # the relief as a tilt in world space: x along the face (world Y or X), y down (v grows downwards)
        along, fall = g.mask(n, "r"), g.mul(g.mask(n, "g"), g.const(-1.0))
        tilt = g.append(g.append(zero, along) if facing_x else g.append(along, zero), fall)
        ts = g.append(g.dot(tilt, tangent), g.dot(tilt, bitangent))
        col = g.add(col, g.mul(c, weight))
        nxy = g.add(nxy, g.mul(ts, weight))
        nz = g.add(nz, g.mul(g.mask(n, "b"), weight))
    return g.mul(col, shade), g.append(nxy, nz)


# No stretch of ground is one colour: (where it is lush, damp or overgrown, where it is dry or bleached), times the layer's
# own. They change over some 6 m and again over some 60 m, near and far alike.
GROUND_TONES = {
    "Grass": ((0.50, 0.72, 0.72), (1.16, 0.98, 1.00)), "ForestFloor": ((0.66, 0.90, 0.62), (1.22, 1.06, 1.10)),
    "Sand": ((0.91, 0.90, 0.88), (1.07, 1.07, 1.08)), "Ash": ((0.72, 0.76, 0.82), (1.28, 1.20, 1.14)),
    "Rock": ((0.80, 0.90, 0.76), (1.16, 1.08, 1.06)), "Dirt": ((0.80, 0.82, 0.80), (1.18, 1.14, 1.10)),
}
# A texture that repeats every few metres draws a grid over a plain (the ash's bright cracks were ruled lines). So these
# layers lie in two ways, in patches of some 6 m: as they are, and turned and a little larger (Graph.reads only).
TURNED_LAYERS = {"Grass", "ForestFloor", "Sand", "WetSand", "Ash", "Rock", "Dirt"}
TURN = (math.cos(math.radians(67.0)), math.sin(math.radians(67.0)))
TURNED_TILES = 0.83


def _turned_reads(g, when, uv, turned, textures):
    """Graph.reads of a ground layer (colour, normal map, more ...), laid as it is where `turned` is 0 and turned where it
    is 1. -> [colour RGB, normal, R of each other texture]. One of the two is read almost everywhere, not both."""
    c, s = (g.const(k) for k in TURN)
    u, v = g.mul(g.mask(uv, "r"), g.const(TURNED_TILES)), g.mul(g.mask(uv, "g"), g.const(TURNED_TILES))
    round_uv = g.append(g.add(g.sub(g.mul(u, c), g.mul(v, s)), g.const(0.37)), g.add(g.add(g.mul(u, s), g.mul(v, c)), g.const(0.61)))
    some = g.sat(g.mul(when, g.const(1.0 / UNSEEN)))
    straight = g.reads(g.mul(some, g.sub(g.one_minus(turned), g.const(UNSEEN))), uv, textures)
    other = g.reads(g.mul(some, g.sub(turned, g.const(UNSEEN))), round_uv, [("", tex, kind) for _, tex, kind in textures])
    n = other[1]
    x, y = g.mask(n, "r"), g.mask(n, "g")
    back = g.append(g.append(g.add(g.mul(x, c), g.mul(y, s)), g.sub(g.mul(y, c), g.mul(x, s))), g.mask(n, "b"))
    return [g.lerp(g.mask(straight[0], "rgb"), g.mask(other[0], "rgb"), turned), g.lerp(g.mask(straight[1], "rgb"), back, turned),
            *(g.lerp(g.mask(a, "r"), g.mask(b, "r"), turned) for a, b in zip(straight[2:], other[2:]))]


def _terrain_surface(g, uv, info, world_m, frame, road=None):
    """The ground at `uv` (island-normalised, the splat maps' layout): colour, normal, roughness.

    Eight layers (T_Terrain_<Layer>_BC / _N / _R / _H) chosen by the splat maps and blended by height
    (_height_blend). road = (paving, earth): extra 0..1 coverages laid over the result with the very same
    blend, first the terrain's own Dirt layer (trodden earth: footpaths), then its Paving layer - 0 gives
    the terrain exactly, 1 that layer - which is what M_DA_Road draws on road ribbons, footpaths and bridge
    decks, so paving, path, verge and ground are one continuous surface.
    frame: _terrain_frame, for the layers that are projected from the side as well (CLIFF_LAYERS).
    Returns (colour, normal, roughness, tone): the large-scale variation (brightness, GROUND_TONES) is applied after
    the fade to the far colour map (_terrain_finish), so it does not change with distance."""
    splat_a = g.tex("SplatA", T("T_TerrainSplatA"), S_MSK, uv)
    splat_b = g.tex("SplatB", T("T_TerrainSplatB"), S_MSK, uv)
    # large-scale brightness variation breaks up visible tiling
    var = g.tex("VariationNoise", T("T_Noise"), S_LIN, g.mul(uv, g.const(6.0)))
    var2 = g.tex("VariationNoise2", T("T_Noise"), S_LIN, g.mul(uv, g.const(41.0)), param=False)
    vmix = g.add(g.mul(var, g.const(0.6), "R"), g.mul(var2, g.const(0.4), "R"))
    brightness = g.lerp(g.const(0.82), g.const(1.15), vmix)
    fields, wide = _patches(g, uv, 3100.0 / (world_m * 100.0)), _patches(g, uv, 31000.0 / (world_m * 100.0))
    turned = _smooth01(g, g.sat(g.add(g.mul(g.sub(g.mask(fields, "r"), g.const(0.5)), g.const(5.0)), g.const(0.5))))
    dry = g.add(g.mul(g.mask(fields, "g"), g.const(0.45)), g.mul(g.mask(wide, "b"), g.const(0.55)))
    dry = g.add(dry, g.mul(g.sub(vmix, g.const(0.5)), g.const(0.45)))        # (frayed, or they are the shadows of clouds)
    # (the mean of two fields crowds round the middle)
    dry = _smooth01(g, g.sat(g.add(g.mul(g.sub(dry, g.const(0.5)), g.scalar("ToneContrast", 1.5)), g.const(0.5))))
    splats = {"A": splat_a, "B": splat_b}
    weights = {name: g.sat(splats[splat[0]], splat[1]) for name, splat in TERRAIN_LAYERS if splat and splats[splat[0]] is not None}
    shares, rest = _layer_shares(g, weights)
    # Where each layer is seen: a layer without weight is exactly absent (_height_blend), and so is everything under a
    # paved road or a trodden path. What is not seen is not read (Graph.reads).
    bare, laid = None, {}
    if road is not None:
        cover, earth = (g.sat(part) for part in road)
        bare = g.mul(g.one_minus(cover), g.one_minus(earth))
        laid = {"Dirt": g.mul(earth, g.one_minus(cover)), "Paving": cover}
    seen = {name: w if bare is None else g.mul(w, bare) for name, w in {"Grass": rest, **weights}.items()}
    # fine noise (about 7 m and 2.5 m) that frays the edge of every transition - where there is one: nothing but the
    # strongest layer is left elsewhere
    most = seen["Grass"]
    for name in weights:
        most = g.maxn(most, seen[name])
    mixed = g.sub(g.one_minus(most) if bare is None else g.sub(bare, most), g.const(UNSEEN))
    for name, part in laid.items():
        seen[name] = g.maxn(seen[name], part) if name in seen else part
    if road is not None:
        mixed = g.maxn(mixed, g.sub(g.maxn(g.mul(cover, g.one_minus(cover)), g.mul(earth, g.one_minus(earth))), g.const(UNSEEN)))
    fray1, = g.reads(mixed, g.mul(uv, g.const(world_m / 7.0)), [("", T("T_Noise"), S_LIN)])
    fray2, = g.reads(mixed, g.mul(uv, g.const(world_m / 2.6)), [("", T("T_Noise"), S_LIN)])
    fray = g.add(g.mul(g.mask(fray1, "r"), g.const(0.6)), g.mul(g.mask(fray2, "r"), g.const(0.4)))
    color = normal = rough = height = tone = None
    paving = dirt = None
    for name, splat in TERRAIN_LAYERS:
        tile_m = float(info.get(name, {}).get("tile_m", 4.0))
        tiles, tint = g.scalar(f"{name}Tiles", world_m / tile_m), g.vector(f"{name}Tint", (1, 1, 1))
        when = g.sub(seen[name], g.const(UNSEEN))
        h_tex = T(f"T_Terrain_{name}_H")      # relief; a flat 0.5 without it (plain cross-fade edges)
        textures = [
            (f"{name}Albedo", T(f"T_Terrain_{name}_BC"), S_COL), (f"{name}Normal", T(f"T_Terrain_{name}_N"), S_NRM),
            (f"{name}Rough", T(f"T_Terrain_{name}_R"), S_MSK), *([(f"{name}Height", h_tex, S_MSK)] if h_tex is not None else [])]
        if name in TURNED_LAYERS and g.branching:                 # (read everywhere, the second copy costs too much)
            c, n, r, *relief = _turned_reads(g, when, g.mul(uv, tiles), turned, textures)
        else:
            c, n, r, *relief = (g.mask(t, "rgb" if i < 2 else "r") for i, t in enumerate(g.reads(when, g.mul(uv, tiles), textures)))
        c, h = g.mul(c, tint), relief[0] if relief else g.const(0.5)
        own = g.lerp(*(g.const3(t) for t in GROUND_TONES[name]), dry) if name in GROUND_TONES else g.const3((1.0, 1.0, 1.0))
        if name in CLIFF_LAYERS:
            c, n = _cliff_layer(g, name, c, n, tiles, tint, world_m, frame, when)
        if name == "Paving":
            paving = (c, n, r, h, own)
        if name == "Dirt":
            dirt = (c, n, r, h, own)
        if splat is None:
            color, normal, rough, height, tone = c, n, r, h, own
            continue
        a = _height_blend(g, shares[name], h, height, name, noise=fray)
        color = g.lerp(color, c, a)
        normal = g.lerp(normal, n, a)
        rough = g.lerp(rough, r, a)
        height = g.lerp(height, h, a)
        tone = g.lerp(tone, own, a)
    if road is not None:
        for layer, name, amount in ((dirt, "Dirt", earth), (paving, "Paving", cover)):
            c, n, r, h, own = layer
            a = _height_blend(g, amount, h, height, name, noise=fray)
            color = g.lerp(color, c, a)
            normal = g.lerp(normal, n, a)
            rough = g.lerp(rough, r, a)
            height = g.lerp(height, h, a)
            tone = g.lerp(tone, own, a)
    return color, normal, rough, g.mul(tone, brightness)


# the wash on the beach: how far it runs up (share of the wet band of T_WaterShore), its foam, how dark and how glossy
# it leaves the sand; and its clock, the same as the sea's (OPEN_LOOK)
SWASH_LOOK = (("SwashReach", 0.75), ("SwashFoam", 1.2), ("SwashDarken", 0.56), ("SwashRough", 0.10),
              ("ShoreSpeed", 0.12), ("ShoreWobble", 0.9))


def _swash(g, uv, shore, under, color, rough, look, level, patches):
    """The wash of the sea on the beach: (colour, roughness, damp 0..1) with a film of water running up the sand and back on
    the clock of the sea's foam bands (_shore_phase), foam along its edge, and damp sand up to where it reaches.
    Only by the sea (told by height) and only where the coast is open to it (T_WaveMask.G).
    look: its parameters by name (SWASH_LOOK). patches: smooth fields of a metre or two (_patches). level: the colour of sand without the ripples of the wind, which the
    waves have smoothed as far as they run."""
    mask_tex = T("T_WaveMask")
    if mask_tex is None:
        return color, rough, g.const(0.0)
    wp = g.node(unreal.MaterialExpressionWorldPosition)
    xy = g.mask(wp, "rg")
    low = g.one_minus(g.sat(g.mul(g.sub(g.mask(wp, "b"), g.const(120.0)), g.const(1.0 / 80.0))))
    open_coast = g.mask(g.tex("", mask_tex, S_MSK, uv, param=False, clamp=True), "g", "RGB")
    here = g.mul(g.mul(open_coast, low), g.one_minus(under))
    reach = look["SwashReach"]
    time = g.node(unreal.MaterialExpressionTime)
    clock = _shore_phase(g, xy, time, look["ShoreSpeed"], look["ShoreWobble"], when=here)
    foam_tex, blob_ch, lace_ch = _foam_texture()
    foam, = g.reads(here, g.mul(xy, g.const(1.0 / 300.0)), [("", foam_tex, S_LIN)])
    # T_WaterShore.A falls from 1 at the waterline to 0 some metres up: the film covers all above its edge, which
    # is frayed by the foam texture's patches
    climb = g.add(shore, g.mul(g.sub(g.mask(foam, blob_ch.lower()), g.const(0.5)), g.const(0.10)), "A", "")
    edge = g.one_minus(g.mul(g.mul(reach, _run_up(g, clock)), open_coast))
    # (a good way past the foam: the wave before this one ran farther, and only sand that is wet and bare shines)
    highest = g.one_minus(g.mul(g.op(unreal.MaterialExpressionMin, g.add(reach, g.const(0.22)), g.const(0.97)), open_coast))
    film = g.mul(g.sat(g.mul(g.sub(climb, edge), g.const(14.0))), here)
    # (frayed like the film and drying out over its last stretch: with a clean edge it was a sheet of plastic)
    soaked = g.add(shore, g.add(g.mul(g.sub(g.mask(patches, "g"), g.const(0.5)), g.const(0.06)),
                                g.mul(g.sub(g.mask(foam, blob_ch.lower()), g.const(0.5)), g.const(0.10))), "A", "")
    damp = g.mul(g.sat(g.mul(g.sub(soaked, highest), g.const(6.0))), here)
    color = g.lerp(color, level, g.mul(damp, g.const(0.95)))
    color = g.mul(color, g.lerp(g.const(1.0), look["SwashDarken"], damp))
    rough = g.op(unreal.MaterialExpressionMin, rough, g.lerp(g.const(1.0), g.const(0.16), damp))
    rough = g.lerp(rough, look["SwashRough"], film)
    # the edge of the film carries foam; what trails behind it on the way is lace
    off_edge = g.sub(climb, edge)
    line = g.mul(g.sat(g.mul(off_edge, g.const(25.0))),
                 g.one_minus(g.sat(g.mul(g.sub(off_edge, g.const(0.05)), g.const(4.5)))))
    cover = g.mul(g.mul(line, here), look["SwashFoam"])
    white = _flood(g, cover, g.lerp(g.mask(foam, blob_ch.lower()), g.mask(foam, lace_ch.lower()), g.const(0.5)), g.const(2.5))
    # (a film of bubbles, thick only in the middle: one white from edge to edge is torn paper)
    # (not told by the texture's bubbles: these are dots, and as large as here they were printed cloth)
    grain = g.mask(foam, blob_ch.lower())
    froth = g.mul(g.const3((0.85, 0.89, 0.92)), g.mul(g.lerp(g.const(0.66), g.const(1.0), grain), g.lerp(g.const(0.78), g.const(1.0), white)))
    white = g.mul(white, g.lerp(g.const(0.55), g.const(1.0), g.maxn(grain, g.mul(white, white))))
    return g.lerp(color, froth, white), g.lerp(rough, g.const(0.6), white), damp


def _sea_bed(g, color, level, shore, wet, under, xy):
    """The ground of the sea and of its beach (told by height): where waves run the ripples of the dry sand are gone -
    they are in its colour too, so the island's plain colour map takes over - and from 1.5 m down meadows of sea grass
    lie in patches on the sand; bare, the bed was an airbrushed ramp from sand to blue."""
    z = g.mask(g.node(unreal.MaterialExpressionWorldPosition), "b")
    low = g.one_minus(g.sat(g.mul(g.sub(z, g.const(120.0)), g.const(1.0 / 80.0))))
    color = g.lerp(color, level, g.mul(g.mul(wet, low), g.const(0.75)))
    # Clean sand on the bed is pale: the water does the darkening. With the tone of damp sand, and the orange of the
    # dry beach, every shallow was brown as tea.
    pale = g.mul(level, g.const3((1.16, 1.23, 1.28)))
    color = g.lerp(color, pale, g.mul(g.mul(under, low), g.const(0.85)))
    # (frayed by the relief of the foam, which is patches within patches: a smooth field gave round discs, here and
    # there with an edge as straight as a ruler)
    deep = g.sat(g.mul(g.sub(g.mask(shore, "r"), g.const(0.17)), g.const(7.0)))
    bed = g.mul(deep, g.sat(g.mul(z, g.const(-1.0))))
    turned = g.append(g.dot(xy, g.append(g.const(0.82), g.const(0.57))), g.dot(xy, g.append(g.const(-0.57), g.const(0.82))))
    broad = g.mask(_patches(g, turned, 9700.0, bed), "r")
    foam_tex, blob_ch, _lace = _foam_texture()
    frayed = g.mask(g.reads(bed, g.mul(turned, g.const(1.0 / 3700.0)), [("", foam_tex, S_LIN)])[0], blob_ch.lower())
    grass = g.add(g.mul(broad, g.const(0.55)), g.mul(frayed, g.const(0.45)))
    grass = _smooth01(g, g.sat(g.mul(g.sub(grass, g.const(0.50)), g.const(4.0))))
    there = g.mul(g.mul(grass, deep), g.mul(g.sat(g.mul(z, g.const(-1.0 / 100.0))), g.const(0.72)))
    return g.lerp(color, g.const3((0.045, 0.060, 0.028)), there)


def _terrain_finish(g, uv, color, normal, rough, brightness, mpc, frame=None):
    """Far-distance macro colour, wet shoreline, water darkening and caustics, then the outputs - shared by
    the terrain and the road material so the two cannot drift apart.
    frame: None = the normal is in the mesh's own tangent space (the terrain: its UVs are the island's);
    else the _terrain_frame to turn it with, and it goes out in world space."""
    # far distance: blend to the baked colour map so the island reads well from afar
    macro = g.tex("ColorMap", T("T_TerrainColor"), S_COL, uv, clamp=True)
    depth = g.node(unreal.MaterialExpressionPixelDepth)
    far = g.one_input(unreal.MaterialExpressionSaturate, g.mul(g.sub(depth, g.const(12000.0)), g.const(1.0 / 50000.0)))
    final = g.lerp(color, macro, g.mul(_smooth01(g, far), g.scalar("MacroBlend", 0.75)), "", "RGB")
    final = g.mul(final, brightness)
    roughness = g.mul(rough, g.scalar("RoughnessScale", 1.0))
    shore_tex = T("T_WaterShore")
    # (declared even without the maps, so instances can always set them)
    swash_look = {name: g.scalar(name, value) for name, value in SWASH_LOOK}
    if shore_tex is not None:
        sh = g.tex("", shore_tex, S_MSK, uv, param=False, clamp=True)
        # wet up to an uneven edge some 20 cm above the water, as the last waves left it: ground darkens where water
        # reached it and nowhere else. Told by its height (B, see dai/water.py shore_map), so the edge follows the water.
        ground_xy = g.mask(g.node(unreal.MaterialExpressionWorldPosition), "rg")
        # (smooth patches of a metre or two; frayed by the foam's threads it looked like cracks in the sand)
        below = g.mul(g.sub(g.mask(sh, "b"), g.const(0.5)), g.const(2.0 * SHORE_GROUND_M))    # metres under water
        # (by the sea less: 20 cm of height are metres of a flat beach, and the edge looked like the shadow of a cloud)
        by_sea = g.one_minus(g.sat(g.mul(g.sub(g.mask(g.node(unreal.MaterialExpressionWorldPosition), "b"), g.const(120.0)),
                                         g.const(1.0 / 80.0))))
        # (half a metre above all water, and not by the sea, nothing of this is left)
        patches = _patches(g, ground_xy, 700.0, g.maxn(by_sea, g.add(below, g.const(0.5))))
        fray = g.sub(g.mask(patches, "r"), g.const(0.5))
        ragged = g.mul(fray, g.lerp(g.const(0.22), g.const(0.05), by_sea))
        # (higher along a river: its standing waves lap 24 cm up the bank)
        wet = g.sat(g.mul(g.add(below, g.add(ragged, g.lerp(g.const(0.38), g.const(0.26), by_sea))),
                          g.lerp(g.const(14.0), g.const(9.0), by_sea)))
        wet = g.mul(wet, g.scalar("WetStrength", 0.8))
        under = g.sat(g.mul(below, g.const(6.0)))
        # No meadow under water: what is green there and on the wet rim is mud (the paint of the layers is coarser than
        # the banks, so grass ran on into every river).
        light = g.dot(final, g.const3((0.3, 0.6, 0.1)))
        green = g.sat(g.mul(g.div(g.sub(g.mask(final, "g"), g.mask(final, "r")), g.maxn(light, g.const(0.01))), g.const(4.0)))
        final = g.lerp(final, g.mul(light, g.const3((1.02, 0.80, 0.54))), g.mul(green, wet))
        # wet sand / soil: darker, more saturated, glossier; under water the submerged tone takes over
        final = g.mul(final, g.lerp(g.lerp(g.const(1.0), g.const(0.5), wet), g.scalar("SubmergedDarken", 0.52), under))
        # damp ground, not a puddle: at 0.17 every bank and beach mirrored the white sky over its own darkening
        # (nor a smoother strip along the water's edge: that was a pale streak up the bank)
        roughness = g.lerp(roughness, g.const(0.42), wet)
        level = g.mul(macro, g.lerp(g.const(1.0), g.const3((0.62, 0.66, 0.70)), wet))
        final = _sea_bed(g, final, level, sh, wet, under, ground_xy)
        final, roughness, damp = _swash(g, uv, sh, under, final, roughness, swash_look, level, patches)
        # the wash and the waves level the ripples the wind has blown into the dry sand (and only level sand can shine)
        smooth = g.sat(g.maxn(g.maxn(wet, under), damp))
        # Under water the ground has next to no gloss (water against wet stone, not air), or the bed mirrors the sky
        # through the water and shallows turn milky.
        roughness = g.lerp(roughness, g.const(1.0), under)
        # But the engine fades the reflection of single layer water out over the last 50 cm it is looked through ("to
        # avoid seeing triangles"), and every waterline was airbrushed. The ground under it mirrors what is missing.
        # (by the sea and the lake only: along a river that falls the map is some centimetres off, and there it was a pale
        # line up the bank)
        height = g.mask(g.node(unreal.MaterialExpressionWorldPosition), "b")
        at_lake = g.one_minus(g.sat(g.mul(g.sub(g.one_input(unreal.MaterialExpressionAbs, g.sub(height, g.const(3000.0))),
                                                g.const(60.0)), g.const(1.0 / 30.0))))
        # the lake laps at its beach: its edge moves up and down by a finger's breadth, and it is an edge
        lap = g.mul(g.sin(g.add(g.mul(g.node(unreal.MaterialExpressionTime), g.const(0.23)),
                                g.mask(_patches(g, ground_xy, 900.0, g.mul(at_lake, g.sat(g.add(below, g.const(0.02))))), "b"))),
                    g.mul(at_lake, g.const(0.012)))
        lapped = g.sat(g.mul(g.add(below, lap), g.const(70.0)))
        final = g.mul(final, g.lerp(g.const(1.0), g.const(0.80), g.mul(g.mul(lapped, at_lake), g.one_minus(under))))
        seen = g.div(below, _view_z(g))                                                         # metres along the view
        film = g.mul(g.mul(lapped, g.one_minus(g.sat(g.mul(seen, g.const(2.0))))), g.maxn(at_lake, by_sea))
        roughness = g.lerp(roughness, g.const(0.15), film)
        g.out(g.lerp(g.lerp(g.const(0.5), g.const(0.04), under), g.const(0.255), film), unreal.MaterialProperty.MP_SPECULAR)
        caustics_tex = T("T_Caustics")
        if caustics_tex is not None:
            wxy = g.mask(g.node(unreal.MaterialExpressionWorldPosition), "rg")
            # Only under water and only by day. Ripples focus the light from some 40 cm down; deeper the lines spread out
            # and cross until none is left (R: 0 at the waterline .. 1 at >= 8 m)
            shallow = g.one_minus(g.mask(sh, "r", "RGB"))
            amount = g.mul(g.mul(g.sat(g.mul(below, g.const(2.5))), g.mul(shallow, g.mul(shallow, shallow))),
                           g.scalar("CausticStrength", 2.0))
            if mpc is not None:
                amount = g.mul(amount, g.one_minus(night_factor(g, mpc)))
                # a low sun glances off the water, and what does get in lies far to the side and mostly in shadow
                amount = g.mul(amount, g.sat(g.mul(g.sub(g.mask(_sun(g, mpc), "b"), g.const(0.15)), g.const(3.0))))
            # bent by smooth fields of some metres: laid straight, its even cells were a honeycomb
            warp = g.sub(g.mask(_patches(g, wxy, 1100.0, amount), "rg"), g.const(0.5))
            net = _caustic_net(g, caustics_tex, g.add(g.mul(g.mul(wxy, g.append(g.const(1.0), g.const(0.68))),
                                                            g.scalar("CausticScale", 1.0 / 300.0)), g.mul(warp, g.const(0.13))),
                               g.node(unreal.MaterialExpressionTime), when=amount)
            lit = amount
            # the waves above focus it here and blur it there, in places of some 5 m
            amount = g.mul(amount, g.lerp(g.const(-0.1), g.const(1.3), g.mask(_patches(g, wxy, 1700.0, lit), "r")))
            amount = g.maxn(amount, g.const(0.0))
            # the net gathers the light it takes from between its lines: the bed as a whole gets no brighter
            # (squared: thin bright lines on an even bed; as it is, the net shows as dark cells - a reptile's skin)
            final = g.mul(final, g.maxn(g.add(g.mul(g.sub(g.mul(net, net), g.const(CAUSTIC_SQUARE_MEAN)), amount), g.const(1.0)), g.const(0.3)))
    g.out(final, unreal.MaterialProperty.MP_BASE_COLOR)
    strength = g.scalar("NormalStrength", 1.0)
    if shore_tex is not None:
        strength = g.mul(strength, g.lerp(g.const(1.0), g.const(0.08), smooth))
    normal = g.lerp(g.const3((0, 0, 1)), normal, strength)
    if frame is not None:
        # the terrain's tangent frame rebuilt on another mesh (M_DA_Road): the layer normals light a ribbon or
        # a bridge deck exactly as they light the ground, whatever UVs and rotation that mesh has
        vn, tangent, bitangent = frame
        ws = g.add(g.add(g.mul(tangent, g.mask(normal, "r")), g.mul(bitangent, g.mask(normal, "g"))),
                   g.mul(vn, g.mask(normal, "b")))
        normal = g.one_input(unreal.MaterialExpressionNormalize, ws)
    g.out(normal, unreal.MaterialProperty.MP_NORMAL)
    g.out(roughness, unreal.MaterialProperty.MP_ROUGHNESS)


def _terrain_inputs():
    try:
        info = C.load_json("terrain_layers.json")
    except Exception:  # noqa: BLE001
        info = {}
    try:
        world_m = float(C.load_json("layout.json")["world"]["size"]) / 100.0
    except Exception:  # noqa: BLE001 - layout.json is optional for a material-only rebuild
        world_m = C.WORLD_SIZE_M   # Tools/dai/config.py WORLD_SIZE (see common.py)
    return info, world_m


def build_terrain(mpc=None):
    """8-layer splat terrain with full-colour (photo or procedural) layer textures:
    T_Terrain_<Layer>_BC / _N / _R / _H, per-layer tiling from Data/terrain_layers.json. The layers are
    blended by height (LAYER_BLEND), never cross-faded.
    With T_WaterShore (same layout as the splat maps: R depth, G shore distance, B height of the
    ground to the water, A how far up the beach): the ground is darker and smoother where the water has just been (WetStrength), darker under water
    (SubmergedDarken), and under water by day a moving caustic network (T_Caustics, world aligned, _caustic_net)
    brightens it - strongest in the shallows. On open beaches the wash of the sea runs up and down (_swash)."""
    return _built_with_branches("M_DA_Terrain", lambda g: _draw_terrain(g, mpc))


def _draw_terrain(g, mpc):
    info, world_m = _terrain_inputs()
    uv = g.node(unreal.MaterialExpressionTextureCoordinate)
    # MirrorY = 1 for a level built with a mirrored Y axis (only the side projections of cliffs need it here)
    frame = _terrain_frame(g, g.lerp(g.const(1.0), g.const(-1.0), g.scalar("MirrorY", 0.0)))
    color, normal, rough, bright = _terrain_surface(g, uv, info, world_m, frame)
    _terrain_finish(g, uv, color, normal, rough, bright, mpc)


def build_road(mpc=None):
    """M_DA_Road - road ribbons, footpaths and paved bridge decks: the terrain material looked up by world
    position instead of mesh UVs, with the terrain's own layers laid over it by the mesh's vertex colour:
    R = paving coverage (a mesh without vertex colours is paved all over), G - R = trodden earth (the
    footpaths from a road to the doors of the houses beside it).

    Because it *is* the terrain's surface function, a ribbon whose rim is painted 0 shows there exactly what
    the ground under it shows (the dirt verge the splat map paints along every road, the paving of a plaza it
    ends on), and its paved middle is the same stone, at the same scale and brightness, as any paved ground:
    road, verge, pad and bridge deck meet without a seam. The layer normals are applied in the terrain's
    tangent frame (world space output), not the mesh's. MirrorY = 1 for a level built with a mirrored Y axis."""
    return _built_with_branches("M_DA_Road", lambda g: _draw_road(g, mpc))


def _draw_road(g, mpc):
    info, world_m = _terrain_inputs()
    xy = g.mask(g.node(unreal.MaterialExpressionWorldPosition), "rg")
    iuv = g.add(g.mul(xy, g.const(1.0 / ISLAND_SIZE_CM)), g.const(-ISLAND_MIN_CM / ISLAND_SIZE_CM))
    iu, iv = g.mask(iuv, "r"), g.mask(iuv, "g")
    mirror = g.scalar("MirrorY", 0.0)
    uv = g.append(iu, g.lerp(iv, g.one_minus(iv), mirror))
    vc = g.node(unreal.MaterialExpressionVertexColor)
    cover = g.mul(vc, g.scalar("Paving", 1.0), "R", "")
    # earth = G - R: green alone is a footpath; white (a mesh without colours) and the greys of the road
    # ribbons carry none
    earth = g.mul(g.sat(g.sub(vc, vc, "G", "R")), g.scalar("Earth", 1.0))
    frame = _terrain_frame(g, g.lerp(g.const(1.0), g.const(-1.0), mirror))
    color, normal, rough, bright = _terrain_surface(g, uv, info, world_m, frame, road=(cover, earth))
    g.settings(tangent_space_normal=False)
    _terrain_finish(g, uv, color, normal, rough, bright, mpc, frame=frame)


# --------------------------------------------------------------------------- instances
KIND_PARENT = {
    "opaque": "M_DA_Master", "foliage": "M_DA_Foliage", "glass": "M_DA_Glass", "emissive": "M_DA_Emissive",
    "water": "M_DA_Water", "pool": "M_DA_PoolWater", "river": "M_DA_River",
    "lava": "M_DA_Lava", "hologram": "M_DA_Hologram", "smoke": "M_DA_Smoke",
    "beam": "M_DA_Beam", "waterfall": "M_DA_Waterfall", "flow": "M_DA_WaterFlow", "terrain": "M_DA_Terrain",
    "road": "M_DA_Road", "surfspray": "M_DA_SurfSpray", "rapidspray": "M_DA_RapidSpray",
    "pbr": "M_DA_PBR", "pbr_foliage": "M_DA_PBRFoliage",
    "pbr_foliage_whole": "M_DA_PBRFoliageWhole", "toon_masked_whole": "M_DA_ToonWhole",
    "toon": "M_DA_Toon", "toon_masked": "M_DA_ToonMasked", "outline": "M_DA_Outline",
    "cel": "M_DA_Cel", "cel_masked": "M_DA_CelMasked",
}

CHANNEL = {"R": (1, 0, 0), "G": (0, 1, 0), "B": (0, 0, 1), "A": (0, 0, 0)}

NIGHT_ONLY_EMISSIVE = {"M_LampGlow", "M_LighthouseLamp"}

# palette key -> M_DA_WaterFlow scalar parameter (default = the master's)
FLOW_PARAMS = (("opacity", "Opacity", 0.55), ("flow", "FlowSpeed", 2.4), ("streak", "StreakScale", 1.6),
               ("stretch", "StreakStretch", 4.0), ("foam_scale", "FoamScale", 1.0), ("foam_speed", "FoamSpeed", 1.0),
               ("base", "Base", 0.25), ("contrast", "Contrast", 1.8), ("sparkle", "Sparkle", 0.5),
               ("wobble", "Wobble", 1.0), ("breakup", "Breakup", 0.25),
               ("clump", "ClumpScale", 1.0), ("neck", "Neck", 0.0))


# palette key -> scalar parameter, per water kind (missing keys keep the master's default). OPEN_LOOK holds those the
# sea, the lake and - for the ends of the river - M_DA_River share.
WATER_PARAMS = (("responsive", "Responsive"), ("phase_g", "PhaseG"), ("crest", "Crest"), ("crest_start", "CrestStart"), ("crest_gain", "CrestGain"),
                ("gusts", "Gusts"), ("streaks", "Streaks"), ("variety", "CrestVariety"), ("surf", "SurfHeight"),
                ("trail", "Trail"), ("trail_start", "TrailStart"), ("trail_fade1", "TrailFade1"),
                ("trail_fade2", "TrailFade2"), ("crest_glow", "CrestGlow"), ("wave_amount", "WaveAmount"))
CLEAR_PARAMS = (("phase_g", "PhaseG"), ("responsive", "Responsive"), ("rough_near", "RoughNear"), ("specular", "Specular"),
                ("path_fix", "PathCorrection"), ("wave_strength", "WaveStrength"))
POOL_PARAMS = CLEAR_PARAMS + (("wave_scale", "WaveScale"), ("wave_speed", "WaveSpeed"), ("ripple", "Ripple"),
                              ("ripple_scale", "RippleScale"), ("ripple_speed", "RippleSpeed"),
                              ("caustics", "PoolCaustics"), ("caustic_size", "PoolCausticSize"),
                              ("refraction", "RefractionScale"), ("refraction_max", "RefractionMax"))
RIVER_PARAMS = CLEAR_PARAMS + (("rough_max", "RoughMax"), ("flow", "Flow"), ("foam", "Foam"), ("rapids_cover", "RapidsCover"), ("rapids_air", "RapidsAir"),
                               ("foam_sharp", "FoamSharp"), ("foam_opacity", "FoamOpacity"))
# M_DA_Terrain and M_DA_Road (keys of M_Terrain, which the roads follow)
TERRAIN_PARAMS = (("wet", "WetStrength"), ("submerged", "SubmergedDarken"), ("caustics", "CausticStrength"),
                  ("caustic_scale", "CausticScale"), ("swash_reach", "SwashReach"), ("swash_foam", "SwashFoam"),
                  ("swash_dark", "SwashDarken"), ("swash_rough", "SwashRough"))
# the clock of the wash, which the beach shares with the sea (palette entry with waves="ocean")
SHORE_CLOCK = (("shore_speed", "ShoreSpeed"), ("shore_wobble", "ShoreWobble"))


# ... and all that says when and where its breakers pass, for M_DA_SurfSpray
SURF_CLOCK = SHORE_CLOCK + (("shore_bands", "ShoreBands"), ("shore_reach", "ShoreReach"))


def is_open_water(spec):
    """Palette kind "water" covers the sea and the lake (waves / wave mask / shoreline: M_DA_Water) and, from
    before the pool kind existed, plain still water (aquaria, baths, ponds): that goes on M_DA_PoolWater -
    tangent-space normals, so it also works on faces that are not level, and none of the wave maths."""
    return bool(spec.get("waves") or spec.get("shore") or spec.get("mask"))


def load_water():
    """Data/water.json (wave sets, wave mask, rivers), or {} for a SourceAssets folder without it."""
    try:
        data = C.load_json("water.json")
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 - optional: everything falls back to flat water
        return {}


def wave_slots(waves, mirror_y=False):
    """water.json wave list -> [(A, B, C)] 4-tuples for the Wave<i>A / B / C parameters of M_DA_Water, padded
    with zero-amplitude slots, and the largest possible fold sum(k s A) (FoldMax).
    A = (dir.x / L, dir.y / L, speed / L, phase / 2 pi), B = (A, s A, k A, k s A), C = (dir.x, dir.y, 1 / L, 0);
    a missing / non-positive speed is the deep-water speed sqrt(g L / 2 pi), g = 981 cm/s^2."""
    slots, fold_max = [], 0.0
    for w in list(waves or [])[:WAVE_SLOTS]:
        try:
            dx, dy = float(w["dir"][0]), float(w["dir"][1])
            length, amp = float(w["wavelength"]), float(w["amplitude"])
            steep = min(max(float(w.get("steepness", 0.0)), 0.0), 1.0)
            speed, phase = float(w.get("speed", 0.0)), float(w.get("phase", 0.0))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        norm = (dx * dx + dy * dy) ** 0.5
        if length <= 1.0 or amp == 0.0 or norm < 1e-9:
            continue
        dx, dy = dx / norm, (-dy if mirror_y else dy) / norm
        if speed <= 0.0:
            speed = (981.0 * length / TWO_PI) ** 0.5
        k = TWO_PI / length
        slots.append(((dx / length, dy / length, speed / length, phase / TWO_PI),
                      (amp, steep * amp, k * amp, k * steep * amp), (dx, dy, 1.0 / length, 0.0)))
        fold_max += k * steep * abs(amp)
    while len(slots) < WAVE_SLOTS:
        slots.append(((0.0, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.0)))
    return slots, fold_max


def _water_body(spec):
    """(scattering, absorption) of a body of water in 1/cm. In the palette they are per metre: `scatter` and
    `absorb`, or derived from the colour, times `turbidity`. Scatter / (scatter + absorb) is the colour of deep
    water; their sum is how soon the bed is lost (looking straight down it is dimmed by exp(-2 sum depth): the
    engine counts the way of the light down to it as well)."""
    c = spec["color_linear"]
    scatter = spec.get("scatter") or [v * 0.35 for v in c[:3]]
    absorb = spec.get("absorb") or (0.45 - c[0] * 0.3, 0.08 + (0.4 - c[1]) * 0.1, 0.05 + (0.4 - c[2]) * 0.1)
    k = PER_METRE * float(spec.get("turbidity", 1.0))
    return tuple(float(v) * k for v in scatter), tuple(float(v) * k for v in absorb)


def _set_water_body(mi, spec, scatter="ScatterColor", absorption="Absorption"):
    for param, value in zip((scatter, absorption), _water_body(spec)):
        MEL.set_material_instance_vector_parameter_value(mi, param, C.lc(value))


def _set_scalars(mi, spec, params, prefix=""):
    """The parameters whose palette key `spec` has. params = [(key, parameter, ...)]."""
    for key, param, *_ in params:
        if key in spec:
            MEL.set_material_instance_scalar_parameter_value(mi, prefix + param, float(spec[key]))


PLUNGE_RADIUS_CM = 1500.0      # the sheet is 13 m wide at the foot (features.py build_waterfall)


def _set_plunge(mi, spec, mirror_y=False):
    """Where the falls hit the lake (_plunge)."""
    at = (0.0, 0.0, 1000.0, 0.0)
    if spec.get("waves") == "lake":
        try:
            fall = next(s for s in C.load_json("layout.json")["specials"] if s["kind"] == "waterfall")
            at = (fall["loc"][0], -fall["loc"][1] if mirror_y else fall["loc"][1], PLUNGE_RADIUS_CM, 1.0)
        except Exception as e:  # noqa: BLE001 - no layout yet: a lake without falls
            C.log(f"M_LakeWater: no falls in layout.json ({e})")
    MEL.set_material_instance_vector_parameter_value(mi, "Plunge", C.lc(at[:3], at[3]))


def _set_fall(mi, mirror_y=False):
    """Where the falls stand, for M_DA_Waterfall's threads and frayed sides: from the layout's "waterfall" special
    (its yaw is the way the water leaps out)."""
    try:
        fall = next(s for s in C.load_json("layout.json")["specials"] if s["kind"] == "waterfall")
        lip, a = fall["props"]["lip"], math.radians(fall["yaw"])
        across = (-math.sin(a), math.cos(a))
        middle = (lip[0] * across[0] + lip[1] * across[1]) * 0.01
        across = (across[0], -across[1] if mirror_y else across[1])     # (y and the direction flip: same middle)
        scalars = {"FootZ": fall["loc"][2] * 0.01, "FallHeight": fall["props"]["height"] * 0.01}
    except Exception as e:  # noqa: BLE001 - no layout yet: the sheet keeps the master's plain direction
        C.log(f"M_Waterfall: no falls in layout.json ({e})")
        return
    MEL.set_material_instance_vector_parameter_value(mi, "Across", C.lc((across[0], across[1], middle)))
    for param, value in scalars.items():
        MEL.set_material_instance_scalar_parameter_value(mi, param, value)


def _set_open_look(mi, spec, prefix="", mirror_y=False):
    """OPEN_LOOK and the wind ripples: `ripples` = rms slopes of the bands and of all that is shorter
    (Tools/dai/water.py ripple_slopes), `wind` = heading, `ripple_fan`, `ripple_size`. Every value is written, also
    the defaults: a parameter removed from the palette must not stay on the instance."""
    values = {param: float(spec.get(key, default)) for key, param, default in OPEN_LOOK}
    slopes = spec.get("ripples") or tuple(RIPPLE_DEFAULTS.values())
    values.update({f"Ripple{band}": float(v) for band, v in zip(RIPPLE_DEFAULTS, slopes)})
    for param, value in values.items():
        MEL.set_material_instance_scalar_parameter_value(mi, prefix + param, value)
    MEL.set_material_instance_vector_parameter_value(mi, prefix + "FoamColor", C.lc(spec.get("foam_color", FOAM_COLOR)))
    vectors = ripple_vectors(float(spec.get("wind", 100.0)), float(spec.get("ripple_fan", 20.0)),
                             float(spec.get("ripple_size", 1.0)), mirror_y)
    for param, v in vectors.items():
        MEL.set_material_instance_vector_parameter_value(mi, prefix + param, C.lc(v[:3], v[3]))


def _open_waters(palette):
    """(parameter prefix, palette entry) of the lake and of the sea."""
    for body, wave_set in (("Lake", "lake"), ("Sea", "ocean")):
        yield body, next((s for s in palette.values() if s.get("kind") == "water" and s.get("waves") == wave_set), None)


def _set_river_ends(mi, spec, palette, mirror_y=False):
    """The look of the waters a river runs into, for the blend at its two ends."""
    for body, other in _open_waters(palette):
        other = dict(other or spec, **({} if other else {"foam": 0.8}))
        _set_water_body(mi, other, f"{body}Scatter", f"{body}Absorption")
        _set_open_look(mi, other, body, mirror_y)
        if body == "Sea":
            MEL.set_material_instance_scalar_parameter_value(mi, "SeaSurfHeight", float(other.get("surf", SURF_HEIGHT)))


def _set_shore_clock(mi, palette, clock=SHORE_CLOCK):
    """The beach washes in time with the sea."""
    sea = dict(_open_waters(palette)).get("Sea") or {}
    defaults = {param: value for _key, param, value in OPEN_LOOK}
    for key, param in clock:
        MEL.set_material_instance_scalar_parameter_value(mi, param, float(sea.get(key, defaults[param])))


def _set_water_instance(mi, spec, water, mirror_y=False):
    """Parameters of an M_DA_Water instance (palette kind "water")."""
    shore = bool(spec.get("shore", False))
    _set_water_body(mi, spec)
    _set_open_look(mi, dict(spec, foam=spec.get("foam", 0.8 if shore else 0.0)), "", mirror_y)
    _set_scalars(mi, spec, WATER_PARAMS)
    _set_plunge(mi, spec, mirror_y)
    body = water.get(str(spec.get("waves", "")), {}) if spec.get("waves") else {}
    body = body if isinstance(body, dict) else {}
    slots, fold_max = wave_slots(body.get("waves"), mirror_y)
    for i, (a, b, d) in enumerate(slots, 1):
        MEL.set_material_instance_vector_parameter_value(mi, f"Wave{i}A", C.lc(a[:3], a[3]))
        MEL.set_material_instance_vector_parameter_value(mi, f"Wave{i}B", C.lc(b[:3], b[3]))
        MEL.set_material_instance_vector_parameter_value(mi, f"Wave{i}C", C.lc(d[:3], d[3]))
    has_waves = fold_max > 0.0 or any(b[0] != 0.0 for _, b, _ in slots)
    # (a water.json without them: whitecaps from 60 % of the highest fold there can be)
    ref = float(body.get("fold_ref") or fold_max * 0.6)
    trail_max = sum(b[3] for _, b, _ in slots[:TRAIL_SLOTS])
    trail_ref = float(body.get("fold_ref_trail") or trail_max * 0.6)
    scalars = {
        "FoldRef": ref if ref > 1e-6 else 1.0,
        "FoldRefTrail": trail_ref if trail_ref > 1e-6 else 1.0,
        "MaskAmount": 1.0 if spec.get("mask") else 0.0,
        "ShoreAmount": 1.0 if shore else 0.0,
        "Crest": float(spec.get("crest", 0.0)) if has_waves else 0.0,
        "MirrorY": 1.0 if mirror_y else 0.0,
    }
    fade = body.get("fade")
    if isinstance(fade, (list, tuple)) and len(fade) == 2:
        scalars["WaveFadeStart"], scalars["WaveFadeEnd"] = float(fade[0]), float(fade[1])
    for param, value in scalars.items():
        MEL.set_material_instance_scalar_parameter_value(mi, param, value)


def mirror_water_instances(palette, instances):
    """The level is being built with a mirrored Y axis (build.py axis check): point the Gerstner waves and the
    island-wide map lookups of every sea / lake instance the same way, so the material still matches
    ADAIslandManager's wave queries."""
    water = load_water()
    n = 0
    for name, spec in palette.items():
        mi = instances.get(name) or C.load(f"{C.MAT_DIR}/MI_{name}")
        if spec.get("kind") in ("road", "terrain", "river", "surfspray", "rapidspray") and mi is not None:
            # M_DA_Road looks the terrain's maps up by world position: mirror that lookup with the level (and
            # with it the frame in which both materials light the side projections of cliffs); a river looks up
            # the shore map
            try:
                MEL.set_material_instance_scalar_parameter_value(mi, "MirrorY", 1.0)
                if spec["kind"] == "river":
                    _set_river_ends(mi, spec, palette, mirror_y=True)
                MEL.update_material_instance(mi)
                unreal.EditorAssetLibrary.save_loaded_asset(mi)
                n += 1
            except Exception as e:  # noqa: BLE001
                C.warn(f"MI_{name}: mirroring the map lookup failed: {e}")
            continue
        if spec.get("kind") == "waterfall" and mi is not None:
            _set_fall(mi, mirror_y=True)
            MEL.update_material_instance(mi)
            unreal.EditorAssetLibrary.save_loaded_asset(mi)
            n += 1
            continue
        if spec.get("kind") != "water" or not is_open_water(spec) or mi is None:
            continue
        try:
            _set_water_instance(mi, spec, water, mirror_y=True)
            MEL.update_material_instance(mi)
            unreal.EditorAssetLibrary.save_loaded_asset(mi)
            n += 1
        except Exception as e:  # noqa: BLE001
            C.warn(f"MI_{name}: mirroring the water parameters failed: {e}")
    return n


def build_instances(palette, masters, only=None):
    """only: the palette kinds to build (None = all)."""
    out = {}
    water = load_water()
    for name, spec in palette.items():
        kind = spec.get("kind", "opaque")
        if only is not None and kind not in only:
            continue
        if kind in ("toon", "cel") and spec.get("masked"):
            kind = kind + "_masked"
        whole = kind in ("pbr_foliage", "toon_masked") and spec.get("holes") is False        # (its texture's alpha is 1 everywhere)
        still = kind == "water" and not is_open_water(spec) and masters.get("M_DA_PoolWater") is not None
        if still:
            kind = "pool"
        parent = whole and masters.get(KIND_PARENT[kind + "_whole"]) or masters.get(KIND_PARENT.get(kind, "M_DA_Master"))
        if parent is None and kind in ("pool", "river"):
            parent = masters.get("M_DA_Water")      # still water rather than no material at all
            kind = "water" if parent is not None else kind
        if parent is None:
            continue
        mi_name = f"MI_{name}"
        path = f"{C.MAT_DIR}/{mi_name}"
        mi = C.load(path)
        if mi is None:
            mi = C.asset_tools().create_asset(mi_name, C.MAT_DIR, unreal.MaterialInstanceConstant,
                                             unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, parent)
        col = C.lc(spec["color_linear"])
        try:
            if spec.get("kind") in WATER_KINDS:
                # most of their keys are optional: a value taken out of the palette must leave the instance too
                MEL.clear_all_material_instance_parameters(mi)
            if kind in ("foliage", "pbr_foliage"):
                _set_plant(mi, name)
            if kind in ("opaque", "foliage"):
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", float(spec.get("rough", 0.8)))
                if kind == "opaque":
                    MEL.set_material_instance_scalar_parameter_value(mi, "Metallic", float(spec.get("metallic", 0.0)))
                    # (bare metal and what is meant to gleam stays clean)
                    clean = float(spec.get("metallic", 0.0)) > 0.5 or float(spec.get("rough", 0.8)) < 0.3
                    MEL.set_material_instance_scalar_parameter_value(mi, "Weather", 0.25 if clean else 1.0)
                    detail = spec.get("detail")
                    if detail and T(f"T_{detail}_D"):
                        MEL.set_material_instance_texture_parameter_value(mi, "DetailTex", T(f"T_{detail}_D"))
                        MEL.set_material_instance_scalar_parameter_value(mi, "DetailStrength", 1.0)
                        MEL.set_material_instance_scalar_parameter_value(mi, "Tiling", float(spec.get("tiling", 1.0)))
                        if T(f"T_{detail}_N"):
                            MEL.set_material_instance_texture_parameter_value(mi, "DetailNormal", T(f"T_{detail}_N"))
                            MEL.set_material_instance_scalar_parameter_value(mi, "NormalStrength", 0.8)
                    else:
                        MEL.set_material_instance_scalar_parameter_value(mi, "DetailStrength", 0.0)
                        MEL.set_material_instance_scalar_parameter_value(mi, "NormalStrength", 0.0)
            elif kind in ("pbr", "pbr_foliage"):
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", float(spec.get("rough", 0.8)))
                MEL.set_material_instance_scalar_parameter_value(mi, "Metallic", float(spec.get("metallic", 0.0)))
                for key, param in (("base", "BaseTex"), ("normal", "NormalTex"), ("orm", "ORMTex")):
                    if spec.get(key):
                        tex = T(spec[key])
                        if tex:
                            MEL.set_material_instance_texture_parameter_value(mi, param, tex)
                        else:
                            C.warn(f"{mi_name}: texture {spec[key]} missing")
                if spec.get("orm") and T(spec["orm"]):
                    MEL.set_material_instance_scalar_parameter_value(mi, "UseORM", 1.0)
                    rc = spec.get("rough_channel", "G")
                    MEL.set_material_instance_vector_parameter_value(mi, "RoughChannel", C.lc(CHANNEL.get(rc, (0, 1, 0))))
                    # glTF packs metallic in B next to roughness in G; single-channel roughness maps carry no metal
                    MEL.set_material_instance_scalar_parameter_value(mi, "MetalScale", 1.0 if rc == "G" else 0.0)
            elif kind in ("toon", "toon_masked"):
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Fill", float(spec.get("fill", 0.45)))
                MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", float(spec.get("rough", 0.85)))
                detail = spec.get("detail")
                if detail and T(f"T_{detail}_D"):
                    MEL.set_material_instance_texture_parameter_value(mi, "DetailTex", T(f"T_{detail}_D"))
                    MEL.set_material_instance_scalar_parameter_value(mi, "DetailStrength", float(spec.get("detail_strength", 0.55)))
                    MEL.set_material_instance_scalar_parameter_value(mi, "Tiling", float(spec.get("tiling", 1.0)))
                if spec.get("base"):
                    tex = T(spec["base"])
                    if tex:
                        MEL.set_material_instance_texture_parameter_value(mi, "BaseTex", tex)
                    else:
                        C.warn(f"{mi_name}: texture {spec['base']} missing")
            elif kind in ("cel", "cel_masked"):
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Rim", float(spec.get("rim", 0.18)))
                MEL.set_material_instance_scalar_parameter_value(mi, "HairSpec", float(spec.get("spec", 0.0)))
                MEL.set_material_instance_scalar_parameter_value(mi, "Gloss", float(spec.get("gloss", 0.0)))
                # flat parts (eyes, brows, mouth) glow a little more so the post-process never darkens them
                fill = 0.35 if spec.get("cel") == "flat" else 0.08
                MEL.set_material_instance_scalar_parameter_value(mi, "Fill", fill)
                MEL.set_material_instance_scalar_parameter_value(mi, "ShadowTone", shadow_tone(spec))
                if spec.get("base"):
                    tex = T(spec["base"])
                    if tex:
                        MEL.set_material_instance_texture_parameter_value(mi, "BaseTex", tex)
                    else:
                        C.warn(f"{mi_name}: texture {spec['base']} missing")
            elif kind == "outline":
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
            elif kind == "glass":
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Opacity", float(spec.get("opacity", 0.25)))
            elif kind == "emissive":
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Strength", float(spec.get("strength", 5.0)))
                MEL.set_material_instance_scalar_parameter_value(mi, "NightOnly", 1.0 if name in NIGHT_ONLY_EMISSIVE else 0.0)
                tex = spec.get("texture")
                if tex and T(tex):
                    MEL.set_material_instance_texture_parameter_value(mi, "EmissiveTex", T(tex))
                    MEL.set_material_instance_scalar_parameter_value(mi, "UseTexture", 1.0)
            elif kind == "water":
                _set_water_instance(mi, spec, water)
            elif kind in ("pool", "river"):
                _set_water_body(mi, spec)
                if kind == "river" and not still:
                    _set_river_ends(mi, spec, palette)
                    level = (water.get("lake") or {}).get("level")
                    MEL.set_material_instance_scalar_parameter_value(mi, "LakeLevel", float(level or 3000.0))
                    MEL.set_material_instance_scalar_parameter_value(mi, "MirrorY", 0.0)
                _set_scalars(mi, spec, POOL_PARAMS if kind == "pool" else RIVER_PARAMS)
                if kind == "river" and "foam_color" in spec:
                    MEL.set_material_instance_vector_parameter_value(mi, "FoamColor", C.lc(spec["foam_color"]))
                if still and "ripple" not in spec:
                    # plain still water from the "water" kind: no fountain droplets fall into it
                    MEL.set_material_instance_scalar_parameter_value(mi, "Ripple", 0.0)
            elif kind == "road":
                # the terrain's surface with its Paving layer laid on by vertex colour: nothing to tint
                MEL.set_material_instance_scalar_parameter_value(mi, "Paving", float(spec.get("paving", 1.0)))
                MEL.set_material_instance_scalar_parameter_value(mi, "Earth", float(spec.get("earth", 1.0)))
                MEL.set_material_instance_scalar_parameter_value(mi, "MirrorY", 0.0)
                _set_scalars(mi, palette.get("M_Terrain") or {}, TERRAIN_PARAMS)
                _set_shore_clock(mi, palette)
            elif kind == "terrain":
                MEL.set_material_instance_scalar_parameter_value(mi, "MirrorY", 0.0)
                _set_scalars(mi, spec, TERRAIN_PARAMS)
                _set_shore_clock(mi, palette)
            elif kind in ("lava", "beam"):
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Strength", float(spec.get("strength", 1.0)))
            elif kind == "hologram":
                MEL.set_material_instance_vector_parameter_value(mi, "Color", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Intensity", float(spec.get("strength", 4.0)))
            elif kind == "surfspray":
                MEL.set_material_instance_vector_parameter_value(mi, "Color", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Opacity", float(spec.get("opacity", 0.8)))
                MEL.set_material_instance_scalar_parameter_value(mi, "MirrorY", 0.0)
                _set_shore_clock(mi, palette, SURF_CLOCK)
                sea = dict(_open_waters(palette)).get("Sea") or {}
                MEL.set_material_instance_scalar_parameter_value(mi, "SurfHeight", float(sea.get("surf", SURF_HEIGHT)))
            elif kind == "rapidspray":
                MEL.set_material_instance_vector_parameter_value(mi, "Color", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Opacity", float(spec.get("opacity", 0.7)))
                MEL.set_material_instance_scalar_parameter_value(mi, "MirrorY", 0.0)
            elif kind == "smoke":
                MEL.set_material_instance_vector_parameter_value(mi, "Color", col)
            elif kind == "waterfall":
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                MEL.set_material_instance_scalar_parameter_value(mi, "Opacity", float(spec.get("opacity", 0.8)))
                _set_scalars(mi, {k: v for k, v in spec.items() if k != "opacity"}, FLOW_PARAMS)
                _set_fall(mi)
            elif kind == "flow":
                MEL.set_material_instance_vector_parameter_value(mi, "Tint", col)
                for key, param, default in FLOW_PARAMS:
                    MEL.set_material_instance_scalar_parameter_value(mi, param, float(spec.get(key, default)))
        except Exception as e:  # noqa: BLE001
            C.warn(f"{mi_name}: parameter setup failed: {e}")
        MEL.update_material_instance(mi)
        unreal.EditorAssetLibrary.save_loaded_asset(mi)
        out[name] = mi
    C.log(f"material instances: {len(out)}")
    return out


# masters whose look makes up the water; rebuild_water_cli.py builds these alone
WATER_MASTERS = (("M_DA_Water", build_water), ("M_DA_PoolWater", build_pool_water), ("M_DA_River", build_river), ("M_DA_Waterfall", build_waterfall), ("M_DA_WaterFlow", lambda mpc: build_water_flow(mpc=mpc)),
                 ("M_DA_Terrain", build_terrain), ("M_DA_Road", build_road), ("M_DA_SurfSpray", build_surf_spray),
                 ("M_DA_RapidSpray", build_rapid_spray), ("M_DA_WetStone", build_wet_stone),
                 ("M_DA_WetFalls", build_wet_falls))
WATER_KINDS = ("water", "pool", "river", "waterfall", "flow", "terrain", "road", "surfspray", "rapidspray")


def build_water_only(palette):
    """(masters, instances) of the water, the terrain and the roads; every other material stays as it is on disk."""
    C.ensure_dir(C.MAT_DIR)
    mpc = build_mpc()
    masters = {}
    for name, fn in WATER_MASTERS:
        try:
            masters[name] = fn(mpc)
        except Exception as e:  # noqa: BLE001
            C.error(f"master material {name} failed: {e}")
    return masters, build_instances(palette, masters, only=WATER_KINDS)


def build_all(palette):
    C.ensure_dir(C.MAT_DIR)
    mpc = build_mpc()
    masters = {}
    for name, fn in (("M_DA_Master", build_master), ("M_DA_Foliage", build_foliage), ("M_DA_Glass", build_glass),
                     ("M_DA_Emissive", lambda: build_emissive(mpc)), ("M_DA_Water", lambda: build_water(mpc)),
                     ("M_DA_PoolWater", lambda: build_pool_water(mpc)), ("M_DA_River", lambda: build_river(mpc)),
                     ("M_DA_Lava", build_lava), ("M_DA_Hologram", build_hologram), ("M_DA_Smoke", lambda: build_smoke(mpc)),
                     ("M_DA_Beam", build_beam), ("M_DA_Waterfall", lambda: build_waterfall(mpc)),
                     ("M_DA_WaterFlow", lambda: build_water_flow(mpc=mpc)), ("M_DA_Spray", build_spray),
                     ("M_DA_SurfSpray", lambda: build_surf_spray(mpc)), ("M_DA_RapidSpray", lambda: build_rapid_spray(mpc)),
                     ("M_DA_WetStone", build_wet_stone), ("M_DA_WetFalls", build_wet_falls),
                     ("M_DA_Terrain", lambda: build_terrain(mpc)),
                     ("M_DA_Road", lambda: build_road(mpc)),
                     ("M_DA_PBR", lambda: build_pbr("M_DA_PBR")),
                     ("M_DA_PBRFoliage", lambda: build_pbr("M_DA_PBRFoliage", foliage=True)),
                     ("M_DA_PBRFoliageWhole", lambda: build_pbr("M_DA_PBRFoliageWhole", foliage=True, holes=False)),
                     ("M_DA_Toon", lambda: build_toon("M_DA_Toon", mpc)),
                     ("M_DA_ToonWhole", lambda: build_toon("M_DA_ToonWhole", mpc, masked=True, holes=False)),
                     ("M_DA_ToonMasked", lambda: build_toon("M_DA_ToonMasked", mpc, masked=True)),
                     ("M_DA_Outline", lambda: build_outline(mpc)),
                     ("M_DA_Cel", lambda: build_cel("M_DA_Cel", mpc)),
                     ("M_DA_CelMasked", lambda: build_cel("M_DA_CelMasked", mpc, masked=True)),
                     ("PP_DA_Cel", build_cel_post)):
        try:
            masters[name] = fn()
        except Exception as e:  # noqa: BLE001
            C.error(f"master material {name} failed: {e}")
    C.log(f"master materials: {sorted(masters)}")
    instances = build_instances(palette, masters)
    # Written even when nothing in it changed: the date of its file is what tells Tools/build_freshness.py (and with it
    # the packaging script) that the materials were built from today's data. Not in build_water_only: that leaves the
    # other materials as they were.
    unreal.EditorAssetLibrary.save_loaded_asset(mpc, only_if_is_dirty=False)
    return mpc, masters, instances
