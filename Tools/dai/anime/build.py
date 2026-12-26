"""
Builds the anime cast: one shared skeleton, the authored animation takes, a skinned
SK_Anime_<Name> mesh per cast member (+ the duel disk attachment), the face textures, and
Data/cast.json for the Unreal importer. Also annotates layout.json's NPC markers with who stands
where (cast.assign_npcs).

Idle / Walk / Run / Sprint come from the biomechanical gait solver (gait.py, foot-planting IK and a build-
time contact check); every other take is performed on the character's own skeleton (performance.py). Every member
of a skeleton group is exported on one union armature (all hair / outfit helper bones merged), so
Unreal's shared Skeleton imports without a "regenerate skeleton" merge.

    python Tools/build_island.py cast             # build + export the cast
    blender -b --factory-startup -P Tools/build_takes.py -- Sprint   # only the named takes, no mesh is touched
    python Tools/preview_anime.py [ids...]          # Cycles lineup render
"""

import os

import bpy

from .. import config as C
from .. import jsonio, palette, thirdparty
from ..character import export_skeletal
from . import body as B
from . import cast as CAST
from . import cel as CEL
from . import gait as GAIT
from . import manifest as MANIFEST
from . import models as M
from . import performance as ACT
from . import takes as RT
from . import skin as K

OUT_REL = "Meshes/Characters/Anime"
TEX_REL = "Characters"
OUTLINE_COLOR = (0.09, 0.06, 0.07)

# The takes that carry the body over the ground: keyed at the higher rate, contact-checked, published with a speed.
GAITS = {g.name: g for g in (GAIT.WALK, GAIT.RUN, GAIT.SPRINT)}

# state -> (key generator, loop, authored ground speed in cm/s or None)
AUTHORED = {
    "Idle": (GAIT.idle_keys, True, 0.0),
    "Walk": (GAIT.walk_keys, True, GAIT.WALK.speed * 100.0),
    "Run": (GAIT.run_keys, True, GAIT.RUN.speed * 100.0),
    "Sprint": (GAIT.sprint_keys, True, GAIT.SPRINT.speed * 100.0),
    "Jump": (ACT.jump_keys, False, None),
    "Fall": (ACT.fall_keys, True, None),
    "Land": (ACT.land_keys, False, None),
    "Swim": (ACT.swim_keys, True, None),
    "Tread": (ACT.tread_keys, True, None),
    "Duel": (ACT.duel_keys, True, None),
    "Talk": (ACT.talk_keys, True, None),
    "Wave": (ACT.wave_keys, False, None),
    "Yes": (ACT.yes_keys, False, None),
    "No": (ACT.no_keys, False, None),
    "Clap": (ACT.clap_keys, False, None),
    "Interact": (ACT.interact_keys, False, None),
    "Fidget1": (ACT.fidget1_keys, False, None),
    "Fidget2": (ACT.fidget2_keys, False, None),
    "Sit": (ACT.sit_keys, True, None),
    "Ride": (ACT.ride_keys, True, None),
}
# Takes with both shoes on the ground from the first frame to the last.
STANDING = ("Idle", "Duel", "Talk", "Wave", "Yes", "No", "Clap", "Interact", "Fidget1", "Fidget2")


def frame_rate(state):
    """Keys per second of a take: the gaits need more of them to keep a planted foot planted between keys."""
    return GAIT.LOCO_FPS if state in GAITS else GAIT.FPS


def key_name(cid):
    return "".join(p.capitalize() for p in cid.split("_"))


# --------------------------------------------------------------------------- materials
def _toon(name, color, **kw):
    palette.register({name: dict(kind="toon", color=tuple(color), rough=0.85, fill=kw.pop("fill", 0.5), **kw)})
    return name


def disk_materials():
    return dict(disk=_toon("M_Anime_DuelDisk", (0.78, 0.80, 0.84)), gold=_toon("M_Anime_DiskGold", (0.95, 0.72, 0.22)),
                glow=_register_glow())


def _register_glow():
    palette.register({"M_Anime_DiskGlow": dict(kind="emissive", color=(0.25, 0.85, 1.0), strength=6.0)})
    return "M_Anime_DiskGlow"


# --------------------------------------------------------------------------- preview materials (Cycles)
def _cel_nodes(nt, color, p, code=None):
    """Cel ramp (cel.py) as Cycles nodes: half-Lambert step against the key light, tinted shadow side, rim on
    the lit side, angel-ring highlight for hair, the gloss response of the outfits (code: the socket with the
    gloss code, cel.GLOSS). Returns the shaded colour socket (rendered as emission)."""
    def math_node(op, a=None, b=None, va=None, vb=None):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, (sock, val) in enumerate(((a, va), (b, vb))):
            if sock is not None:
                nt.links.new(sock, n.inputs[i])
            elif val is not None:
                n.inputs[i].default_value = val
        return n.outputs[0]

    def mix_rgb(fac, a, b, blend="MIX"):
        n = nt.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        n.blend_type = blend
        if isinstance(fac, float):
            n.inputs["Factor"].default_value = fac
        else:
            nt.links.new(fac, n.inputs["Factor"])
        for sock, val in ((n.inputs[6], a), (n.inputs[7], b)):
            if isinstance(val, tuple):
                sock.default_value = (*val, 1.0)
            else:
                nt.links.new(val, sock)
        return n.outputs[2]

    if p["cel"] == "flat":
        return color
    geo = nt.nodes.new("ShaderNodeNewGeometry")

    def step(sock, lo, hi):
        n = nt.nodes.new("ShaderNodeMapRange")
        nt.links.new(sock, n.inputs["Value"])
        n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = lo, hi
        return n.outputs["Result"]

    def vec(op, a, b):
        n = nt.nodes.new("ShaderNodeVectorMath")
        n.operation = op
        nt.links.new(a, n.inputs[0])
        if b is not None:
            nt.links.new(b, n.inputs[1])
        return n.outputs["Value" if op == "DOT_PRODUCT" else "Vector"]
    gloss = None
    if code is not None:
        gloss = math_node("DIVIDE", math_node("SUBTRACT", None, code, 1.0), None, None, CEL.GLOSS_CODE)
        G = CEL.GLOSS
        metal = step(gloss, *G["metal"])
        # metal mirrors the ground below the horizon and the sky above it
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        refl = vec("REFLECT", vec("SCALE", geo.outputs["Incoming"], None), geo.outputs["Normal"])
        refl.node.inputs[0].links[0].from_node.inputs["Scale"].default_value = -1.0
        nt.links.new(refl, sep.inputs[0])
        up_ = math_node("MULTIPLY_ADD", step(sep.outputs["Z"], *G["horizon"]), None, None, G["sky"] - G["ground"])
        up_.node.inputs[2].default_value = G["ground"]
        k = math_node("MULTIPLY_ADD", metal, math_node("SUBTRACT", up_, None, None, 1.0))
        k.node.inputs[2].default_value = 1.0
        scale = nt.nodes.new("ShaderNodeVectorMath")
        scale.operation = "SCALE"
        nt.links.new(color, scale.inputs[0])
        nt.links.new(k, scale.inputs["Scale"])
        color = scale.outputs["Vector"]
    light = nt.nodes.new("ShaderNodeCombineXYZ")
    for i, v in enumerate(CEL.LIGHT_DIR):
        light.inputs[i].default_value = v
    norm_l = nt.nodes.new("ShaderNodeVectorMath")
    norm_l.operation = "NORMALIZE"
    nt.links.new(light.outputs[0], norm_l.inputs[0])
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(norm_l.outputs[0], dot.inputs[1])
    half = math_node("MULTIPLY_ADD", dot.outputs["Value"], None, None, 0.5)
    half.node.inputs[2].default_value = 0.5
    ramp = nt.nodes.new("ShaderNodeMapRange")
    ramp.interpolation_type = "SMOOTHSTEP"
    nt.links.new(half, ramp.inputs["Value"])
    ramp.inputs["From Min"].default_value = p["threshold"] - p["soft"]
    ramp.inputs["From Max"].default_value = p["threshold"] + p["soft"]
    lit = ramp.outputs["Result"]
    shadow = mix_rgb(1.0, color, tuple(p["shadow"]), "MULTIPLY")
    if p.get("shadow2"):
        # second step: the core shadow
        ramp2 = nt.nodes.new("ShaderNodeMapRange")
        ramp2.interpolation_type = "SMOOTHSTEP"
        nt.links.new(half, ramp2.inputs["Value"])
        ramp2.inputs["From Min"].default_value = p["threshold2"] - p["soft"]
        ramp2.inputs["From Max"].default_value = p["threshold2"] + p["soft"]
        deep = mix_rgb(1.0, color, tuple(p["shadow2"]), "MULTIPLY")
        shadow = mix_rgb(ramp2.outputs["Result"], deep, shadow)
    out = mix_rgb(lit, shadow, color)
    if p.get("terminator"):
        # a thin saturated band on the shadow side of the edge
        w = max(0.05, p["soft"] * 1.6)
        tr = nt.nodes.new("ShaderNodeMapRange")
        tr.interpolation_type = "SMOOTHSTEP"
        nt.links.new(half, tr.inputs["Value"])
        tr.inputs["From Min"].default_value = p["threshold"] - p["soft"] - w
        tr.inputs["From Max"].default_value = p["threshold"] - p["soft"] * 0.5
        band = math_node("MULTIPLY", tr.outputs["Result"], math_node("SUBTRACT", None, lit, 1.0))
        band = math_node("MULTIPLY", band, None, None, p.get("terminator_strength", 0.3))
        out = mix_rgb(band, out, mix_rgb(1.0, color, tuple(p["terminator"]), "MULTIPLY"))
    if p["rim"] > 0:
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.35
        rim_ramp = nt.nodes.new("ShaderNodeMapRange")
        rim_ramp.interpolation_type = "SMOOTHSTEP"
        nt.links.new(lw.outputs["Facing"], rim_ramp.inputs["Value"])
        rim_ramp.inputs["From Min"].default_value = 0.72
        rim_ramp.inputs["From Max"].default_value = 0.80
        rim = math_node("MULTIPLY", rim_ramp.outputs["Result"], lit)
        rim = math_node("MULTIPLY", rim, None, None, p["rim"])
        if gloss is not None:
            more = math_node("MULTIPLY_ADD", gloss, None, None, CEL.GLOSS["rim"])
            more.node.inputs[2].default_value = 1.0
            rim = math_node("MULTIPLY", rim, more)
        # the rim takes the surface's own colour (white would bleach dark hair and cloth to grey)
        out = mix_rgb(rim, out, mix_rgb(0.14, color, (1.0, 0.98, 0.95)), "ADD")
    if gloss is not None:
        G = CEL.GLOSS
        nh = vec("DOT_PRODUCT", geo.outputs["Normal"], vec("NORMALIZE", vec("ADD", geo.outputs["Incoming"], norm_l.outputs[0]), None))
        edge = math_node("MULTIPLY_ADD", gloss, None, None, G["nh"][1] - G["nh"][0])       # shinier: narrower
        edge.node.inputs[2].default_value = G["nh"][0]
        hot = step(math_node("SUBTRACT", nh, edge), 0.0, G["soft"])
        hot = math_node("MULTIPLY", math_node("MULTIPLY", hot, lit), math_node("MULTIPLY", math_node("MULTIPLY", gloss, gloss), None, None, G["strength"][1]))
        out = mix_rgb(1.0, out, mix_rgb(hot, (0.0, 0.0, 0.0), mix_rgb(0.45, color, (1.0, 0.97, 0.92))), "ADD")
    if p["spec"] > 0:
        # angel ring: an annulus of N.H (half vector between the light and the eye) - on a head of hair that is
        # the glossy arc round the crown; the spiky strands break it into strand-wise streaks
        view = nt.nodes.new("ShaderNodeVectorMath")
        view.operation = "ADD"
        nt.links.new(geo.outputs["Incoming"], view.inputs[0])
        nt.links.new(norm_l.outputs[0], view.inputs[1])
        hv = nt.nodes.new("ShaderNodeVectorMath")
        hv.operation = "NORMALIZE"
        nt.links.new(view.outputs[0], hv.inputs[0])
        nh = nt.nodes.new("ShaderNodeVectorMath")
        nh.operation = "DOT_PRODUCT"
        nt.links.new(geo.outputs["Normal"], nh.inputs[0])
        nt.links.new(hv.outputs[0], nh.inputs[1])
        r0, r1 = CEL.RING_NH
        up = nt.nodes.new("ShaderNodeMapRange")
        up.interpolation_type = "SMOOTHSTEP"
        nt.links.new(nh.outputs["Value"], up.inputs["Value"])
        up.inputs["From Min"].default_value, up.inputs["From Max"].default_value = r0 - 0.015, r0
        down = nt.nodes.new("ShaderNodeMapRange")
        down.interpolation_type = "SMOOTHSTEP"
        nt.links.new(nh.outputs["Value"], down.inputs["Value"])
        down.inputs["From Min"].default_value, down.inputs["From Max"].default_value = r1 + 0.015, r1
        band = math_node("MULTIPLY", up.outputs["Result"], down.outputs["Result"])
        band = math_node("MULTIPLY", band, lit)
        sp = math_node("MULTIPLY", band, None, None, p["spec"])
        out = mix_rgb(sp, out, (1.0, 0.97, 0.92), "SCREEN")
    return out


def preview_material(name):
    """Toon look for Blender previews: banded diffuse + flat fill light, inverted-hull ink lines."""
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    spec = palette.MATERIALS.get(name, dict(kind="opaque", color=(1, 0, 1)))
    kind = spec.get("kind")
    if kind not in ("toon", "outline"):
        from .. import blend
        return blend.material(name)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    lin = palette.srgb_to_linear(spec["color"])
    if kind == "outline":
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        ink = nt.nodes.new("ShaderNodeEmission")
        ink.inputs["Color"].default_value = (*lin, 1.0)
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(geo.outputs["Backfacing"], mix.inputs[0])
        nt.links.new(ink.outputs[0], mix.inputs[1])
        nt.links.new(tr.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs[0])
        return mat
    col = nt.nodes.new("ShaderNodeRGB")
    col.outputs[0].default_value = (*lin, 1.0)
    src = col.outputs[0]
    tex = None
    if spec.get("base"):
        img_path = os.path.join(C.OUT_TEXTURES, spec["base"] + ".png")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(img_path, check_existing=True)
        src = tex.outputs["Color"]
    alpha = tex.outputs["Alpha"] if tex is not None and spec.get("masked") else None
    if spec.get("gloss") and tex is not None:
        tex.image.alpha_mode = "CHANNEL_PACKED"                  # alpha is data here, not coverage
    shaded = _cel_nodes(nt, src, CEL.params(name, spec), tex.outputs["Alpha"] if spec.get("gloss") and tex is not None else None)
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(shaded, em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.0
    add = em
    if alpha is not None:
        cut = nt.nodes.new("ShaderNodeMath")
        cut.operation = "GREATER_THAN"
        cut.inputs[1].default_value = 0.5
        nt.links.new(alpha, cut.inputs[0])
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(cut.outputs[0], mix.inputs[0])
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(add.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs[0])
    else:
        nt.links.new(add.outputs[0], out.inputs[0])
    mat.diffuse_color = (*lin, 1.0)
    return mat


# --------------------------------------------------------------------------- characters
def design_of(entry):
    """(design key, design) of a cast entry (atelier.designs)."""
    from .atelier import designs
    key = entry["design"]
    return key, designs.all_designs()[key]


def artist_model(cid, entry):
    """Registry key of an artist-made model that replaces this slot / design ("cast_models" in
    Tools/thirdparty/registry/anime.json), if its file is installed. See Docs/CHARACTER_MODELS.md."""
    reg = thirdparty.registry()
    over = reg.get("cast_models") or {}
    key = over.get(cid) or over.get(entry.get("design", "")) or entry.get("model")
    spec = (reg.get("anime_models") or {}).get(key) if key else None
    if spec and os.path.exists(thirdparty.tp_path(spec["file"])):
        return key
    return None


def use_artist_model(entry, model):
    """Point a cast entry at an artist model: its own measured height drives the runtime scale."""
    spec = thirdparty.registry()["anime_models"][model]
    entry["model"] = model
    entry.setdefault("body", {}).setdefault("female", bool(spec.get("female", entry.get("female"))))
    if spec.get("height"):
        entry["base_height"] = float(spec["height"])
    entry["scale"] = CAST.scale_of(entry)
    return entry


def build_character(cid, entry, arm, log=print):
    """Build a cast entry's atelier design on the shared cast skeleton."""
    from .atelier import build as ATELIER
    key, design = design_of(entry)
    if entry.get("expression") is not None:          # portrait frames: another resting expression
        design = dict(design, expression=entry["expression"])
    return ATELIER.build_character(key, design, arm, preview_material, log=log)


def build_disk(arm, name="SK_Anime_DuelDisk"):
    """Duel disk skinned to this skeleton's left forearm (separate mesh, follows the body in Unreal)."""
    asm = K.Assembly(name)
    for mb, fn, ol in B.duel_disk(disk_materials(), *_disk_bones(arm)):
        asm.add(mb, fn, ol)
    return asm.build(arm, material_fn=preview_material)


def bake_takes(arm, log=print, states=None):
    """The animation takes onto `arm`, all of them or only `states`. Returns {state: (action, loop, speed)}."""
    out = {}
    for state, (fn, loop, speed) in AUTHORED.items():
        if states is not None and state not in states:
            continue
        act = RT.pose_action(arm, f"A_Anime_{state}", fn(arm))
        if state in GAITS:
            metrics = GAIT.validate(arm, act, GAITS[state], log)
            speed = metrics["speed"] * 100.0
        elif state in STANDING:
            GAIT.validate_standing(arm, act, state, log, loop=loop)
        out[state] = (act, loop, speed)
    RT._assign(arm, None)
    return out


# --------------------------------------------------------------------------- stage
PROCEDURAL = "Cast"      # skeleton group of the atelier characters (the whole default cast)


# FBX key thinning. The exporter's default of 1.0 lets the planted shoes wander by up to a centimetre in a long take;
# this keeps every joint within 0.2 mm of the solved pose for a quarter more file size.
KEY_SIMPLIFY = 0.02


def stance_state(cid):
    """Name of a character's own idle in its group's "anims" (cast.json); the clip is A_Anime_<Name>_Idle, which
    UDAAvatarComponent plays in place of the group's A_Anime_<Group>_Idle."""
    return f"Idle_{key_name(cid)}"


def _export_takes(arm, group, out_dir, log, stances=None, states=None):
    """stances: {cid: gait.STANCES name} of the group's members that stand their own way.
    states: only these shared takes (build_takes); None exports all of them."""
    scene = bpy.context.scene
    takes = bake_takes(arm, log, states)
    names = {}
    for cid, stance in sorted((stances or {}).items()):
        act = RT.pose_action(arm, f"A_Anime_{stance_state(cid)}", GAIT.idle_keys(arm, stance))
        GAIT.validate_standing(arm, act, "Idle", log)
        takes[stance_state(cid)] = (act, True, None)
        names[stance_state(cid)] = f"A_Anime_{key_name(cid)}_Idle"
    anims = {}
    for state, (act, loop, speed) in takes.items():
        RT._assign(arm, act)
        scene.render.fps = frame_rate(state)
        f0, f1 = (int(round(v)) for v in act.frame_range)
        scene.frame_start, scene.frame_end = f0, max(f1, f0 + 1)
        name = names.get(state, f"A_Anime_{group}_{state}")
        export_skeletal([arm], arm, os.path.join(out_dir, f"{name}.fbx"), {"ARMATURE"}, anim=act, simplify=KEY_SIMPLIFY,
                        deform_only=False)
        entry = dict(name=name, file=f"{OUT_REL}/{name}.fbx", loop=loop,
                     seconds=round((f1 - f0) / scene.render.fps, 3))
        if state in GAITS:
            entry["speed"] = round(speed, 1)
        anims[state] = entry
    scene.render.fps = GAIT.FPS
    RT._assign(arm, None)
    speeds = ", ".join(f"{s.lower()} {anims[s]['speed']} cm/s" for s in GAITS if s in anims)
    log(f"  anime: {group}: {len(takes)} takes" + (f", {speeds}" if speeds else ""))
    return anims


def build_takes(states, log=print, out_dir=None, publish=True):
    """Bake and export only the named shared takes, for every skeleton group in cast.json, and add them to it.

    The full stage builds every character first, because the shared skeleton is the union of their bones. The duel
    disk of a group is exported on that same union armature, so its file already holds the skeleton the takes need
    and no mesh has to be rebuilt or re-exported. Returns {group: anims}."""
    from .. import blend, thirdparty as TP
    unknown = [s for s in states if s not in AUTHORED]
    if unknown:
        raise ValueError(f"unknown take(s) {unknown}; known: {sorted(AUTHORED)}")
    cast_path = os.path.join(C.OUT_DATA, "cast.json")
    out_dir = out_dir or os.path.join(C.OUT_DIR, OUT_REL)
    made = {}
    for group, g in jsonio.read_json(cast_path)["groups"].items():
        blend.reset_scene()
        objs = TP.import_file(os.path.join(C.OUT_DIR, *g["duel_disk"]["file"].split("/")))
        arm = next(o for o in objs if o.type == "ARMATURE")
        made[group] = _export_takes(arm, group, out_dir, log, states=states)
    if publish:
        # read again: the export takes a while and another stage may have rewritten the manifest meanwhile
        info = jsonio.read_json(cast_path)
        for group, anims in made.items():
            merged = {**info["groups"][group]["anims"], **anims}
            shared = [s for s in AUTHORED if s in merged]        # the order the full stage writes
            info["groups"][group]["anims"] = {s: merged[s] for s in shared + [s for s in merged if s not in AUTHORED]}
        jsonio.write_json(cast_path, info, indent=1)
    return made


def _disk_bones(arm):
    b = arm.data.bones["lowerarm_l"]
    return tuple(b.head_local), tuple(b.tail_local)


def _merge_rig(base, arm, mesh, log=print):
    """Add the bones `arm` uses that `base` lacks, then rebind `mesh` to `base`.

    Each cast member is built from the same base model but restyling can keep or remove hair /
    outfit helper bones. Exporting every member with one union armature keeps Unreal's shared
    Skeleton complete, so importing a member can never trigger a "regenerate the skeleton"
    merge (which invalidates the meshes and takes already imported).
    """
    if base is arm:
        return
    order = []
    def walk(bone):
        order.append(bone)
        for child in bone.children:
            walk(child)
    for bone in arm.data.bones:
        if bone.parent is None:
            walk(bone)

    for o in bpy.context.scene.objects:
        o.select_set(False)
    base.select_set(True)
    bpy.context.view_layer.objects.active = base
    bpy.ops.object.mode_set(mode="EDIT")
    eb = base.data.edit_bones
    for bone in order:
        if bone.name in eb:
            current = eb[bone.name]
            if (current.head - bone.head_local).length > 1e-4 or (current.tail - bone.tail_local).length > 1e-4:
                log(f"  anime: helper bone {bone.name} differs between cast members; keeping the first rest pose")
            continue
        nb = eb.new(bone.name)
        nb.head = bone.head_local
        nb.tail = bone.tail_local
        try:
            nb.align_roll(bone.z_axis)
        except Exception:  # noqa: BLE001
            nb.roll = bone.roll
        nb.use_deform = bone.use_deform
        nb.use_connect = False
        if bone.parent is not None and bone.parent.name in eb:
            nb.parent = eb[bone.parent.name]
    bpy.ops.object.mode_set(mode="OBJECT")

    for mod in mesh.modifiers:
        if mod.type == "ARMATURE":
            mod.object = base
    world = mesh.matrix_world.copy()
    mesh.parent = base
    mesh.matrix_parent_inverse.identity()
    mesh.matrix_world = world


def _cast_output_files(info):
    """Manifest FBX paths (relative to SourceAssets) for one cast.json document."""
    files = set()

    def add(rel):
        if isinstance(rel, str) and rel:
            files.add(rel.replace("\\", "/"))

    for entry in (info.get("meshes") or {}).values():
        if isinstance(entry, dict):
            add(entry.get("file"))
    for group in (info.get("groups") or {}).values():
        if not isinstance(group, dict):
            continue
        for key in ("base_mesh", "duel_disk"):
            item = group.get(key) or {}
            if isinstance(item, dict):
                add(item.get("file"))
        for anim in (group.get("anims") or {}).values():
            if isinstance(anim, dict):
                add(anim.get("file"))
    return files


def _cast_output_textures(info):
    """Texture paths (relative to SourceAssets/Textures) referenced by the cast materials."""
    textures = set()
    for spec in (info.get("materials") or {}).values():
        base = spec.get("base") if isinstance(spec, dict) else None
        if isinstance(base, str) and base.startswith(TEX_REL + "/"):
            textures.add(base + ".png")
    return textures


def _remove_generated(root, rel, prefix):
    """Delete one generated file only if it stays under root and its prefix."""
    rel = rel.replace("\\", "/")
    if not rel.startswith(prefix):
        return False
    path = os.path.realpath(os.path.join(root, *rel.split("/")))
    root_real = os.path.realpath(root)
    try:
        if os.path.commonpath((root_real, path)) != root_real:
            return False
    except ValueError:
        return False
    if not os.path.isfile(path):
        return False
    os.remove(path)
    return True


def _prune_previous_outputs(old_info, new_info, log):
    """Remove files the previous cast.json owned but the new manifest no longer does.

    This runs only after the new cast.json has been written atomically, so an
    interrupted export leaves the previous manifests and meshes usable.  It is
    skipped for a partial (``only=...``) build: build() merges the rebuilt
    subset into the previous manifest (see merge_partial_manifests), so the
    published cast.json still lists the untouched members that keep their
    exported files - pruning here would delete referenced assets.  Members
    removed from the cast registry are dropped by the next full build.
    """
    if not isinstance(old_info, dict):
        return 0
    removed = 0
    for rel in sorted(_cast_output_files(old_info) - _cast_output_files(new_info)):
        try:
            removed += _remove_generated(C.OUT_DIR, rel, OUT_REL + "/")
        except OSError as exc:
            log(f"  !! anime: could not remove stale {rel}: {exc}")
    for rel in sorted(_cast_output_textures(old_info) - _cast_output_textures(new_info)):
        try:
            removed += _remove_generated(C.OUT_TEXTURES, rel, TEX_REL + "/")
        except OSError as exc:
            log(f"  !! anime: could not remove stale {rel}: {exc}")
    if removed:
        log(f"  anime: removed {removed} stale generated file(s)")
    return removed


def build(log=print, only=None):
    """Every cast member, grouped by skeleton: all members built on the same base model (or the procedural
    fallback rig) share one skeleton, one set of A_Anime_<Group>_<State> takes and one duel disk.

    With ``only`` (a list of cast ids) only those members (plus the player) are rebuilt, but the
    published cast.json still describes the whole cast: the rebuilt ``groups`` / ``meshes`` /
    ``materials`` entries overwrite their previous ones and the untouched members keep theirs
    (merge_partial_manifests), so the importer's stale-cast cleanup never deletes assets that are
    still on disk and still in the manifest.  A partial build also skips stale-file pruning for the
    same reason."""
    from .. import blend
    out_dir = os.path.join(C.OUT_DIR, OUT_REL)
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(os.path.join(C.OUT_TEXTURES, TEX_REL), exist_ok=True)
    # Keep the previous manifest until the new one is complete: the individual
    # FBX/PNG writers are atomic, and stale files are pruned below only after
    # cast.json has been replaced.
    old_info = None
    old_info_error = None
    cast_path = os.path.join(C.OUT_DATA, "cast.json")
    if os.path.exists(cast_path):
        try:
            old_info = jsonio.read_json(cast_path)
        except (OSError, ValueError) as exc:
            old_info_error = exc
            log(f"  !! anime: previous cast.json unreadable ({exc}); stale files will not be pruned")
    entries = CAST.all_entries()
    order = [CAST.PLAYER] + [c for c in entries if c != CAST.PLAYER]
    if only:
        order = [c for c in order if c in only or c == CAST.PLAYER]
    groups = {}
    for cid in order:
        e = entries[cid]
        model = artist_model(cid, e)
        if model:
            use_artist_model(e, model)
        g = key_name(model) if model else PROCEDURAL
        groups.setdefault(g, []).append(cid)
    info = dict(player=CAST.PLAYER, player_female=CAST.PLAYER_FEMALE, groups={}, meshes={}, materials={})
    used = set()
    for group, cids in groups.items():
        blend.reset_scene()
        bpy.context.scene.render.fps = 30
        if group == PROCEDURAL:
            from .atelier import build as ATELIER
            arm = ATELIER.create_skeleton("root")
            built, done = [], {}
            for cid in cids:                      # slots sharing a design share its mesh
                k = entries[cid]["design"]
                if k not in done:
                    done[k] = build_character(cid, entries[cid], arm, log)
                built.append((cid, arm, done[k]))
        else:
            # Build every member once, then merge their helper bones into the first member's
            # armature and export all meshes on that one union skeleton.
            built = []
            for cid in cids:
                a, obj = M.build_model(cid, entries[cid], key_name, log)
                built.append((cid, a, obj))
            arm = built[0][1]
            for cid, a, obj in built[1:]:
                _merge_rig(arm, a, obj, log)
                bpy.data.objects.remove(a, do_unlink=True)
        # (the stances of every member, also in a partial build: the group's "anims" are published as a whole)
        stances = {c: e["stance"] for c, e in entries.items() if e.get("stance") and artist_model(c, e)
                   and key_name(artist_model(c, e)) == group}
        g = dict(skeleton_mesh=None, anims=_export_takes(arm, group, out_dir, log, stances))
        disk = build_disk(arm, f"SK_Anime_{group}_DuelDisk")
        export_skeletal([arm, disk], arm, os.path.join(out_dir, disk.name + ".fbx"), {"ARMATURE", "MESH"},
                        deform_only=False)
        g["duel_disk"] = dict(name=disk.name, file=f"{OUT_REL}/{disk.name}.fbx",
                              materials=[s.material.name for s in disk.material_slots if s.material])
        used.update(g["duel_disk"]["materials"])
        bpy.data.objects.remove(disk, do_unlink=True)
        exported = {}
        for cid, a, obj in built:
            e = entries[cid]
            if id(obj) in exported:               # second slot on the same design: same asset
                info["meshes"][cid] = dict(exported[id(obj)], display=e["name"], dorm=e["dorm"],
                                           scale=e.get("scale", 1.0))
                continue
            name = obj.name
            mats = [s.material.name for s in obj.material_slots if s.material]
            used.update(mats)
            entry = dict(name=name, group=group, display=e["name"], dorm=e["dorm"], scale=e.get("scale", 1.0),
                         tint=e.get("tint", []), female=CAST.is_female(e) or bool(e.get("body", {}).get("female")),
                         materials=mats)
            # every member is tailored / restyled individually: one FBX each, all on the group's
            # union skeleton (the first member's import creates it in Unreal, all others reuse it)
            export_skeletal([arm, obj], arm, os.path.join(out_dir, f"{name}.fbx"), {"ARMATURE", "MESH"},
                            deform_only=False)
            entry["file"] = f"{OUT_REL}/{name}.fbx"
            info["meshes"][cid] = entry
            exported[id(obj)] = entry
            g["skeleton_mesh"] = g["skeleton_mesh"] or name
            log(f"  anime: {name:24s} [{group}] {K.tri_count(obj):6d} tris, {len(mats)} materials")
        for obj in {id(o): o for _, _, o in built}.values():
            bpy.data.objects.remove(obj, do_unlink=True)
        info["groups"][group] = g
    mats = palette.material_json()
    info["materials"] = {k: _cel_spec(k, mats[k]) for k in sorted(used) if k in mats}
    # A partial build publishes the FULL manifest (rebuilt subset merged into the
    # previous document); publishing the subset alone would tell the importer
    # that every untouched member no longer exists and make it delete those
    # assets on the next import.
    if only is not None and old_info is None and old_info_error is not None:
        raise RuntimeError(
            f"partial cast build could not read the previous cast.json ({old_info_error}); "
            "the rebuilt subset alone would describe less of the cast than the importer expects - "
            "run a full build (python Tools/build_island.py cast) to republish the whole manifest")
    published = info if only is None else MANIFEST.merge_partial_manifests(old_info, info)
    if only is not None and not isinstance(old_info, dict):
        log("  !! anime: no previous cast.json to merge the partial build into; "
            "the published manifest only covers its rebuilt members")
    os.makedirs(C.OUT_DATA, exist_ok=True)
    jsonio.write_json(cast_path, published, indent=1)
    if only is None:
        try:
            _prune_previous_outputs(old_info, info, log)
        except Exception as exc:  # noqa: BLE001 - cleanup must not fail a successful export
            log(f"  !! anime: stale-file cleanup failed ({exc}); files left in place")
    annotate_layout(log)
    return published


def _cel_spec(name, spec):
    """Cast toon materials become the cel master in Unreal (M_DA_Cel): shading class + its ramp parameters."""
    if spec.get("kind") != "toon":
        return spec
    out = dict(spec)
    out["kind"] = "cel"
    out.update(CEL.params(name, spec))
    return out


def annotate_layout(log=print):
    """Assign cast members / generic looks to the NPC markers of an existing layout.json."""
    path = os.path.join(C.OUT_DATA, "layout.json")
    if not os.path.exists(path):
        return
    layout = jsonio.read_json(path)
    CAST.assign_npcs(layout.get("npcs", []))
    jsonio.write_json(path, layout, separators=(",", ":"))
    cast = [n["cast"] for n in layout.get("npcs", []) if n.get("cast") and not n.get("tint", True)]
    ambient = [n["name"] for n in layout.get("npcs", []) if n.get("name") and n.get("tint", True)]
    log(f"  anime: layout.json npcs ({len(cast)} named cast, {len(ambient)} ambient identities: "
        f"{', '.join(cast)})")


# --------------------------------------------------------------------------- preview render
def render_lineup(path, ids=None, state="Idle", frame=12, res=(1800, 720), samples=32, view=0.0, log=print,
                  portrait=False, transparent=False, distance=None, target_z=None, entries=None):
    """Cycles toon render of the cast standing in a row (for Docs/renders and quick iteration). portrait: a
    head-and-shoulders close-up of the first character instead (to compare with official portraits).
    transparent: alpha background (no ground), for UI portraits; distance / target_z override the framing;
    entries: optional {id: entry} table (portrait-only cast, expression overrides)."""
    import math
    from .. import blend
    blend.reset_scene()
    scene = bpy.context.scene
    scene.render.fps = frame_rate(state)
    entries = entries or CAST.all_entries()
    ids = ids or list(CAST.CAST)
    shared = None
    spacing = 0.85
    for i, cid in enumerate(ids):
        e = dict(entries[cid])
        model = artist_model(cid, e)
        if model:
            a, obj = M.build_model(cid, use_artist_model(e, model), key_name)
        else:
            if shared is None:
                from .atelier import build as ATELIER
                shared = ATELIER.create_skeleton("root")
                a = shared
            else:
                a = shared.copy()
                a.data = shared.data
                scene.collection.objects.link(a)
            obj = build_character(cid, e, a)
        act = None
        if state in AUTHORED:
            keys = GAIT.idle_keys(a, e.get("stance")) if state == "Idle" and model else AUTHORED[state][0](a)
            act = RT.pose_action(a, f"pose_{cid}", keys)
        RT._assign(a, act)
        sc = e.get("scale", 1.0)
        a.location = ((i - (len(ids) - 1) / 2) * spacing, 0.0, 0.0)
        a.scale = (sc, sc, sc)
        obj.parent = a
    scene.frame_set(frame)
    for o in scene.objects:
        if o.type == "MESH":
            o.visible_shadow = True
    blend.setup_render(res, samples, scene)
    scene.view_settings.view_transform = "Standard"     # flat anime colours, no filmic desaturation
    scene.render.film_transparent = transparent
    if transparent:
        scene.render.image_settings.color_mode = "RGBA"
    world = bpy.data.worlds.new("cast")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.62, 0.74, 0.92, 1.0)
    bg.inputs[1].default_value = 0.9
    scene.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 2.6
    sun.data.angle = math.radians(3)
    sun.rotation_euler = (math.radians(48), 0, math.radians(-22))
    scene.collection.objects.link(sun)
    if not transparent:
        ground = bpy.data.meshes.new("ground")
        ground.from_pydata([(-20, -20, 0), (20, -20, 0), (20, 20, 0), (-20, 20, 0)], [], [(0, 1, 2, 3)])
        g = bpy.data.objects.new("ground", ground)
        gm = bpy.data.materials.new("groundmat")
        gm.diffuse_color = (0.55, 0.62, 0.45, 1)
        gm.use_nodes = True
        gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.36, 0.50, 0.26, 1)
        ground.materials.append(gm)
        scene.collection.objects.link(g)
    width = len(ids) * spacing
    dist = max(3.6, width * 1.45)
    a = math.radians(view)
    if portrait:
        first = next(o for o in scene.objects if o.type == "ARMATURE")
        bpy.context.view_layer.update()
        head = first.matrix_world @ first.pose.bones["head"].head          # posed (the take moves the hips)
        bust = portrait == "bust"                    # head and chest (uniform details) instead of the face
        offset = target_z if target_z is not None else (-0.12 if bust else 0.08)
        tgt = (head.x, head.y, head.z + offset * first.scale.z)   # the head bone sits at the jaw
        d = distance if distance is not None else (1.45 if bust else 0.9)
        cam = blend.camera("cam", (tgt[0] + math.sin(a) * d, -math.cos(a) * d, tgt[2]), tgt, lens=50.0)
    else:
        cam = blend.camera("cam", (math.sin(a) * dist, -math.cos(a) * dist, 1.25), (0.0, 0.0, 0.92), lens=50.0)
    blend.render(cam, path)
    log(f"  lineup -> {path}")
