"""
Third-party (CC0 / CC-BY) asset ingestion.

Curated assets live in Tools/thirdparty/<pack>/<asset>/ (with SOURCE.txt) and are
mapped onto our catalog names by Tools/thirdparty/registry.json:

{
  "props": {
    "SM_PalmTree_A": {
      "file": "quaternius/palm_tall/palm.glb",   # relative to Tools/thirdparty
      "height": 11.0,          # scale so the bounding box is this tall (or "scale": s)
      "rotate": 0,             # extra yaw (deg) so the front faces -Y
      "collision": "trunk",    # trunk | hull | hulls (one for each of "parts" along x) | box | none
      "trunk_radius": 0.35,
      "trunk_at": "post",      # stand the trunk hull under the post itself, not at the pivot (a lamp on an arm)
      "foliage": ["Leaves"],   # material names (or substrings) that are foliage (masked, two-sided, wind)
      "exclude": ["Icosphere"],# object-name substrings to drop
      "turn_out": true,        # turn the closed parts that the source has inside out
      "lined": ["Cloth"],      # material names (or substrings) modelled as one sheet: they get a face for the other side
      "back": 0.6              # an open scan of a rock face: close it with a back that bulges this far, m
    }
  },
  "materials": {               # palette overrides: real PBR texture sets for our palette names
    "M_Grass": {...}
  }
}

For every mesh we import the file with Blender, join and normalise it (pivot at
the base centre, metres, front -Y), rename its materials to unique "MT_<asset>_<n>"
slots, extract the PBR textures into SourceAssets/Textures/ThirdParty/<asset>/ and
register a "pbr" / "pbr_foliage" palette entry per material, which the Unreal
build turns into instances of M_DA_PBR / M_DA_PBRFoliage.
"""

import json
import math
import os
import shutil
import subprocess
import time

import bpy  # must come before bmesh (bmesh is provided by the Blender module)
import bmesh
import numpy as np
from mathutils import Matrix, Vector

from . import config as C
from . import atomic, cache, leaves, palette

TP_DIR = os.path.join(C.TOOLS_DIR, "thirdparty")
REG_PATH = os.path.join(TP_DIR, "registry.json")
TEX_OUT = os.path.join(C.OUT_TEXTURES, "ThirdParty")
# glTF-Transform is picked from the GLTF_TRANSFORM env var first (pin a specific
# binary), then from PATH; a hung process must not stall the build forever.
GLTF_TRANSFORM_TIMEOUT = 120.0
GLTF_TRANSFORM_CANDIDATES = [
    os.environ.get("GLTF_TRANSFORM", ""),
    shutil.which("gltf-transform") or "",
]

_registry = None


REG_DIR = os.path.join(TP_DIR, "registry")
SECTIONS = ("props", "materials", "textures", "terrain", "hdri", "character", "anime_models")


def registry():
    """Merged view of Tools/thirdparty/registry.json + Tools/thirdparty/registry/*.json
    (one fragment per category so curators never edit the same file)."""
    global _registry
    if _registry is None:
        _registry = {k: {} for k in SECTIONS}
        files = []
        if os.path.exists(REG_PATH):
            files.append(REG_PATH)
        if os.path.isdir(REG_DIR):
            files += sorted(os.path.join(REG_DIR, f) for f in os.listdir(REG_DIR) if f.endswith(".json"))
        for f in files:
            with open(f, encoding="utf-8") as fp:
                data = json.load(fp)
            for k, v in data.items():
                if k in SECTIONS and isinstance(v, dict):
                    _registry[k].update(v)
    return _registry


def tp_path(rel):
    return rel if os.path.isabs(rel) else os.path.join(TP_DIR, rel)


def has_prop(name):
    spec = registry()["props"].get(name)
    return bool(spec) and os.path.exists(tp_path(spec["file"]))


# --------------------------------------------------------------------------- import
def _decode_meshopt(path):
    """Blender's bpy wheel lacks the meshopt decoder; decompress with glTF-Transform when needed."""
    cache_dir = os.path.join(C.CACHE_DIR, "decoded")
    os.makedirs(cache_dir, exist_ok=True)
    cache.require_file(path, "meshopt glTF")
    # Two packs may both ship e.g. "tree.glb"; key the cache by the source path as
    # well, or one would silently be decoded into the other's cached copy.
    out = cache.cache_file(cache_dir, path, ".glb")
    if cache.is_fresh(out, path) and cache.is_glb(out):
        return out
    attempts = []
    for tool in GLTF_TRANSFORM_CANDIDATES:
        if not tool or not os.path.exists(tool):
            continue
        started = time.monotonic()
        try:
            # Write next to the cache entry, then publish - a cancelled decode leaves
            # the previous cache untouched.
            with atomic.atomic_path(out) as temp_path:
                # gltf-transform may refuse an existing output path; the unique
                # temp name is ours, so let the CLI create it.
                temp_path.unlink()
                subprocess.run([tool, "copy", path, str(temp_path)], check=True, capture_output=True,
                               timeout=GLTF_TRANSFORM_TIMEOUT)
                if not cache.is_glb(temp_path):
                    raise RuntimeError("gltf-transform produced an invalid GLB")
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            # SubprocessError covers both a failed exit and a hung process
            # (TimeoutExpired); surface which tool failed and how long it took.
            attempts.append(f"{tool} ({time.monotonic() - started:.1f}s): {exc}")
            continue
        print(f"  thirdparty: decoding {os.path.basename(path)} with {tool}", flush=True)
        return out
    detail = "".join(f"\n  {attempt}" for attempt in attempts)
    raise RuntimeError("meshopt-compressed glTF and no working gltf-transform available "
                       "(npm install @gltf-transform/cli and set GLTF_TRANSFORM)" + detail)


def import_file(path):
    cache.require_file(path, "model")
    before = set(bpy.data.objects)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        try:
            bpy.ops.import_scene.gltf(filepath=path)
        except RuntimeError as e:
            if "eshopt" not in str(e):
                raise
            for o in set(bpy.data.objects) - before:
                bpy.data.objects.remove(o, do_unlink=True)
            bpy.ops.import_scene.gltf(filepath=_decode_meshopt(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise ValueError(f"unsupported format: {path}")
    return [o for o in bpy.data.objects if o not in before]


def _join_static(objs, name, exclude=(), include=()):
    """Bake + join the imported meshes. `include` (object-name substrings) picks one variant out of
    multi-variant files (Poly Haven plants ship 4-17 variants side by side)."""
    meshes = [o for o in objs if o.type == "MESH" and len(o.data.polygons) > 0
              and len(o.data.materials) > 0 and not any(x.lower() in o.name.lower() for x in exclude)
              and (not include or any(x.lower() in o.name.lower() for x in include))]
    if not meshes:
        raise RuntimeError(f"{name}: no usable meshes")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    parts = []
    for o in meshes:
        # bake modifiers (incl. armature rest pose) + world transform into a fresh mesh
        eo = o.evaluated_get(depsgraph)
        me = bpy.data.meshes.new_from_object(eo, preserve_all_data_layers=True, depsgraph=depsgraph)
        me.transform(o.matrix_world)
        po = bpy.data.objects.new(o.name + "_baked", me)
        bpy.context.scene.collection.objects.link(po)
        parts.append(po)
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
    if len(parts) > 1:
        with bpy.context.temp_override(active_object=parts[0], selected_editable_objects=parts, selected_objects=parts):
            bpy.ops.object.join()
    obj = parts[0]
    obj.name = name
    obj.data.name = name
    return obj


def _normalise(obj, spec):
    me = obj.data
    if spec.get("rotate"):
        me.transform(Matrix.Rotation(math.radians(spec["rotate"]), 4, "Z"))
    if spec.get("rotate_x"):
        me.transform(Matrix.Rotation(math.radians(spec["rotate_x"]), 4, "X"))
    co = np.empty(len(me.vertices) * 3, np.float64)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    mn, mx = co.min(0), co.max(0)
    s = 1.0
    if spec.get("fit"):
        # exact target size per axis [x, y, z] in metres (null = follow the mean of the given axes) -
        # for modular pieces like fence segments and containers that must tile at catalog dimensions
        ext = mx - mn
        r = [t / max(e, 1e-6) if t else None for t, e in zip(spec["fit"], ext)]
        given = [v for v in r if v]
        k = sum(given) / len(given)
        r = [v or k for v in r]
        off = Vector((-(mn[0] + mx[0]) / 2, -(mn[1] + mx[1]) / 2, -mn[2]))
        me.transform(Matrix.Translation(off))
        me.transform(Matrix.Diagonal((r[0], r[1], r[2], 1.0)))
        me.update()
        return
    if spec.get("height"):
        s = spec["height"] / max(mx[2] - mn[2], 1e-6)
    elif spec.get("width"):
        s = spec["width"] / max(mx[0] - mn[0], mx[1] - mn[1], 1e-6)
    elif spec.get("scale"):
        s = spec["scale"]
    if spec.get("origin", "base") == "base":
        off = Vector((-(mn[0] + mx[0]) / 2, -(mn[1] + mx[1]) / 2, -mn[2] + spec.get("z_offset", 0.0)))
    elif spec["origin"] == "trunk":  # trees: pivot where the trunk meets the ground, not under the crown's
        # bounding-box centre (a leaning palm's foot is metres off it) - so the tree stands where it is placed,
        # its collision cylinder wraps the trunk and the ground fit samples the ground under the real foot
        foot = co[co[:, 2] < mn[2] + 0.04 * (mx[2] - mn[2])]
        cx, cy = np.median(foot[:, 0]), np.median(foot[:, 1])
        off = Vector((-cx, -cy, -mn[2] + spec.get("z_offset", 0.0)))
    elif spec["origin"] == "wall":  # wall-hung props: back face on the pivot plane (+Y = wall)
        off = Vector((-(mn[0] + mx[0]) / 2, -mx[1], -mn[2] + spec.get("z_offset", 0.0)))
    elif spec["origin"] == "top":   # ceiling fixtures: origin at the top centre, hanging down -Z
        off = Vector((-(mn[0] + mx[0]) / 2, -(mn[1] + mx[1]) / 2, -mx[2] + spec.get("z_offset", 0.0)))
    else:
        off = Vector((0, 0, spec.get("z_offset", 0.0)))
    me.transform(Matrix.Translation(off))
    me.transform(Matrix.Diagonal((s, s, s, 1.0)))
    if spec.get("sink"):            # metres below the origin after scaling (boats: origin at the waterline)
        me.transform(Matrix.Translation((0.0, 0.0, -spec["sink"])))
    me.update()


# --------------------------------------------------------------------------- materials / textures
def _image_from(socket, depth=0):
    """Follow links upstream to the first image texture node."""
    if socket is None or not socket.is_linked or depth > 6:
        return None, None
    link = socket.links[0]
    node = link.from_node
    if node.type == "TEX_IMAGE" and node.image is not None:
        return node.image, link.from_socket.name
    if node.type in ("SEPARATE_COLOR", "SEPRGB", "SEPARATE_RGB"):
        img, _ = _image_from(node.inputs[0], depth + 1)
        return img, "channel:" + link.from_socket.name
    if node.type == "NORMAL_MAP":
        return _image_from(node.inputs.get("Color"), depth + 1)
    for inp in node.inputs:
        if inp.is_linked:
            img, out = _image_from(inp, depth + 1)
            if img is not None:
                return img, out
    return None, None


def _save_image(img, path, max_size=2048, mode=None, use_cache=True, fresh_against=None, leaves_of=None):
    """Save / reuse an extracted texture.  With ``fresh_against`` (the source file the
    image came from) an existing cache entry is only reused when it is not older
    than that file - replacing a registered model in place used to silently keep
    its stale cached textures (existence-only freshness). ``leaves_of``: the asset whose
    cut-out leaves it shows (leaves.py)."""
    if use_cache and os.path.isfile(path) and os.path.getsize(path) > 0 \
            and (fresh_against is None or cache.is_fresh(path, fresh_against)):
        return path
    w, h = img.size[:]
    if w == 0 or h == 0:
        return None
    px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, -1)
    px = np.flipud(px)
    ch = px.shape[2]
    from PIL import Image
    arr = (np.clip(px, 0, 1) * 255 + 0.5).astype(np.uint8)
    if ch == 4 and mode != "RGBA" and np.all(arr[..., 3] > 250):
        arr = arr[..., :3]
    elif leaves_of is not None and ch == 4:
        arr = (np.clip(leaves.dressed(arr.astype(np.float32) / 255.0, leaves_of), 0, 1) * 255 + 0.5).astype(np.uint8)
    pil = Image.fromarray(arr if arr.shape[2] != 1 else arr[..., 0])
    if max(w, h) > max_size:
        k = max_size / max(w, h)
        pil = pil.resize((max(1, int(w * k)), max(1, int(h * k))), Image.LANCZOS)
    if path.lower().endswith(".jpg"):
        atomic.save_image(pil.convert("RGB"), path, quality=92)
    else:
        atomic.save_image(pil, path, optimize=True)
    return path


def _srgb(c):
    def f(x):
        return x * 12.92 if x <= 0.0031308 else 1.055 * (x ** (1 / 2.4)) - 0.055
    return tuple(max(0.0, min(1.0, f(v))) for v in c[:3])


def _tint_preview(mat, bsdf, srgb):
    """Mirror the Unreal 'Tint' (BaseTex * Tint) in the Blender material so previews match."""
    nt = mat.node_tree
    lin = list(palette.srgb_to_linear(srgb[:3])) + [1.0]
    sock = bsdf.inputs["Base Color"]
    if not sock.is_linked:
        sock.default_value = lin
        return
    src = sock.links[0].from_socket
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(src, mix.inputs[6])
    mix.inputs[7].default_value = lin
    nt.links.new(mix.outputs[2], sock)


def _safe(name):
    return "".join(ch if ch.isalnum() else "_" for ch in name.split(".")[0]).strip("_") or "Mat"


def cel_paint(path, colors=14, saturation=1.25, brightness=1.06):
    """Re-paint a photo base-colour texture as flat anime-background colour fields: denoise, merge similar
    colours (median cut, no dithering), clean up speckles, then lift saturation a little."""
    from PIL import Image, ImageEnhance, ImageFilter
    im = Image.open(path)
    alpha = im.getchannel("A") if im.mode == "RGBA" else None
    rgb = im.convert("RGB")
    w, h = rgb.size
    small = rgb.resize((max(32, w // 2), max(32, h // 2)), Image.LANCZOS)
    small = small.filter(ImageFilter.MedianFilter(7)).filter(ImageFilter.MedianFilter(5))
    q = small.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    q = q.filter(ImageFilter.MedianFilter(3))
    q = ImageEnhance.Color(q).enhance(saturation)
    q = ImageEnhance.Brightness(q).enhance(brightness)
    q = q.resize((w, h), Image.BILINEAR)
    if alpha is not None:
        q.putalpha(alpha)
        q.save(path, optimize=True)
    elif path.lower().endswith(".jpg"):
        q.save(path, quality=90)
    else:
        q.save(path, optimize=True)


def _swap_preview_image(img, path):
    """Point the Blender image at the processed file so previews show what Unreal gets."""
    try:
        img.filepath = path
        img.reload()
    except Exception:  # noqa: BLE001 - previews only
        pass


def add_outline(obj, thick):
    """Anime ink line: an inverted hull (vertices pushed out along the welded normals, faces flipped) in the
    unlit, one-sided M_InkOutline slot - only its far side shows, as a dark rim around the silhouette."""
    if not thick:
        return
    from . import blend
    me = obj.data
    dims = obj.dimensions
    thick = min(float(thick), max(min(dims), 0.05) * 0.04, 0.02)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    mat = blend.material("M_InkOutline")
    if mat.name not in [m.name for m in me.materials if m]:
        me.materials.append(mat)
    idx = [m.name if m else "" for m in me.materials].index(mat.name)
    for f in bm.faces:
        f.material_index = idx
        f.smooth = True
    hull = bpy.data.meshes.new(me.name + "_ink")
    bm.to_mesh(hull)
    bm.free()
    for m in me.materials:
        hull.materials.append(m)
    ho = bpy.data.objects.new(obj.name + "_ink", hull)
    bpy.context.scene.collection.objects.link(ho)
    ho.matrix_world = obj.matrix_world
    with bpy.context.temp_override(active_object=obj, selected_editable_objects=[obj, ho], selected_objects=[obj, ho]):
        bpy.ops.object.join()


def extract_materials(obj, asset, spec):
    """Rename material slots to MT_<asset>_<n>, export their textures, register palette entries."""
    from . import blend
    foliage = [f.lower() for f in spec.get("foliage", [])]
    toon = bool(spec.get("toon"))
    tex_dir = os.path.join(TEX_OUT, asset)
    max_size = spec.get("max_texture", 1024)
    # (a prop that is only measured in this run, because DAI_EXPORT_ONLY does not name it, keeps its textures)
    keep = not blend.export_wanted(os.path.join(C.OUT_MESHES, "Props", f"SM_{asset}.fbx"))
    for i, slot in enumerate(obj.material_slots):
        mat = slot.material
        if mat is None:
            continue
        orig = mat.name
        # keep_names: slot names stay meaningful (e.g. MT_Student_Shirt) so gameplay code can find them
        new_name = f"MT_{asset}_{_safe(orig)}" if spec.get("keep_names") else f"MT_{asset}_{i}"
        is_foliage = any(f in orig.lower() for f in foliage)
        entry = dict(kind="pbr_foliage" if is_foliage else "pbr", color=(1.0, 1.0, 1.0), rough=0.8, metallic=0.0,
                     detail=None, source_material=orig)
        if toon:   # anime look: cel-painted texture on M_DA_Toon (flat fill light), no normal / ORM maps
            entry.update(kind="toon", fill=float(spec.get("fill", 0.35)), rough=0.85)
        bsdf = None
        if mat.node_tree:
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:
            bc = bsdf.inputs["Base Color"]
            img, _ = _image_from(bc)
            if img is not None:
                ext = ".png" if (is_foliage or bsdf.inputs["Alpha"].is_linked) else ".jpg"
                p = _save_image(img, os.path.join(tex_dir, f"T_{asset}_{i}_BC{ext}"), max_size,
                                mode="RGBA" if ext == ".png" else None, use_cache=keep,
                                leaves_of=asset if is_foliage else None)
                if p:
                    entry["base"] = f"ThirdParty/{asset}/" + os.path.splitext(os.path.basename(p))[0]
                    if toon:
                        marker = os.path.join(C.CACHE_DIR, "cel", os.path.relpath(p, TEX_OUT) + ".done")
                        os.makedirs(os.path.dirname(marker), exist_ok=True)
                        if not keep and (not os.path.exists(marker) or os.path.getmtime(marker) < os.path.getmtime(p)):
                            cel_paint(p)
                            open(marker, "w").close()
                        _swap_preview_image(img, p)
            else:
                entry["color"] = _srgb(bc.default_value)
            if bsdf.inputs["Alpha"].is_linked or is_foliage:
                entry["masked"] = True
                texture = entry.get("base") and os.path.join(os.path.dirname(TEX_OUT), entry["base"] + ".png")
                if not texture or os.path.isfile(texture) and not leaves.has_holes(texture):
                    entry["holes"] = False                # (modelled leaves, glass: drawn as what is solid)
            nimg, _ = _image_from(bsdf.inputs["Normal"])
            if toon:
                nimg = None
                if bsdf.inputs["Normal"].is_linked:     # flat-shaded preview, like the toon master
                    mat.node_tree.links.remove(bsdf.inputs["Normal"].links[0])
            if nimg is not None:
                p = _save_image(nimg, os.path.join(tex_dir, f"T_{asset}_{i}_N.png"), max_size, use_cache=keep)
                if p:
                    entry["normal"] = f"ThirdParty/{asset}/T_{asset}_{i}_N"
            rimg, rch = _image_from(bsdf.inputs["Roughness"])
            if toon:
                rimg = None
            if rimg is not None:
                p = _save_image(rimg, os.path.join(tex_dir, f"T_{asset}_{i}_ORM.png"), max_size, use_cache=keep)
                if p:
                    entry["orm"] = f"ThirdParty/{asset}/T_{asset}_{i}_ORM"
                    # glTF metallicRoughness: roughness in G, metallic in B (via a Separate Color node)
                    entry["rough_channel"] = rch.split(":")[1][:1].upper() if rch and rch.startswith("channel:") else "R"
            else:
                entry["rough"] = float(bsdf.inputs["Roughness"].default_value)
            if not bsdf.inputs["Metallic"].is_linked:
                m = float(bsdf.inputs["Metallic"].default_value)
                metal_words = ("metal", "steel", "iron", "gold", "silver", "chrome", "brass", "copper", "alu")
                # glTF's metallicFactor defaults to 1.0 when unspecified - most low-poly art never meant that
                if not any(w in orig.lower() for w in metal_words):
                    m = 0.0 if m > 0.5 else m * 0.25
                entry["metallic"] = m
        override = spec.get("material_overrides", {}).get(orig.split(".")[0], {})
        entry.update(override)
        if "color" in override and bsdf is not None:
            _tint_preview(mat, bsdf, override["color"])
        stale = bpy.data.materials.get(new_name)      # of an earlier import: this one would be called "....001"
        if stale is not None and stale != mat:
            stale.name = new_name + "_stale"
        mat.name = new_name
        palette.register({new_name: entry})


# --------------------------------------------------------------------------- collision
def collision_meshes(obj, spec):
    """Returns a list of bpy objects named UCX_* (caller renames) approximating the asset."""
    kind = spec.get("collision", "hull")
    if kind == "none":
        return []
    me = obj.data
    co = np.empty(len(me.vertices) * 3, np.float64)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    mn, mx = co.min(0), co.max(0)
    bm = bmesh.new()
    if kind == "trunk":
        r = spec.get("trunk_radius", 0.3)
        h = spec.get("trunk_height", (mx[2] - mn[2]) * 0.55)
        x = y = 0.0
        if spec.get("trunk_at") == "post":
            foot = co[co[:, 2] < mn[2] + 0.04 * (mx[2] - mn[2])]
            x, y = (foot.min(0)[:2] + foot.max(0)[:2]) / 2
        bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=r, radius2=r * 0.8, depth=h,
                              matrix=Matrix.Translation((x, y, h / 2)))
    elif kind == "box":
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co = Vector(((mn[0] + mx[0]) / 2 + v.co.x * (mx[0] - mn[0]),
                           (mn[1] + mx[1]) / 2 + v.co.y * (mx[1] - mn[1]),
                           (mn[2] + mx[2]) / 2 + v.co.z * (mx[2] - mn[2])))
    elif kind == "hulls":  # a long bent thing: a hull for each of its "parts" along x
        bm.free()
        cuts = np.linspace(mn[0], mx[0], spec["parts"] + 1)
        tris = _triangles(me)[1]
        out = []
        for a, b in zip(cuts, cuts[1:]):
            # (all of the triangles that reach into the part, cut off at its ends: no gap between one hull and the next)
            near = tris[(co[tris, 0].min(1) < b) & (co[tris, 0].max(1) > a)]
            pts = co[np.unique(near)].copy()
            pts[:, 0] = pts[:, 0].clip(a, b)
            out.append(_hull(pts))
        return out
    else:  # convex hull of a vertex subsample
        bm.free()
        return [_hull(co)]
    return [_hull_object(bm)]


def _hull(co):
    """Convex hull of the points, as an object."""
    bm = bmesh.new()
    pts = co if len(co) < 4000 else co[np.random.default_rng(0).choice(len(co), 4000, replace=False)]
    verts = [bm.verts.new(Vector(p)) for p in pts]
    res = bmesh.ops.convex_hull(bm, input=verts)
    for v in res.get("geom_interior", []) + res.get("geom_unused", []):
        if isinstance(v, bmesh.types.BMVert) and v.is_valid:
            bm.verts.remove(v)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(8), verts=bm.verts[:], edges=bm.edges[:])
    return _hull_object(bm)


def _hull_object(bm):
    cme = bpy.data.meshes.new("col")
    bm.to_mesh(cme)
    bm.free()
    co_obj = bpy.data.objects.new("col", cme)
    bpy.context.scene.collection.objects.link(co_obj)
    return co_obj


# --------------------------------------------------------------------------- public API
_built = {}


def _decimate(obj, max_tris):
    """Photoscans ship at 60k-150k triangles; collapse-decimate to a per-asset budget (keeps UVs)."""
    if not max_tris:
        return
    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    if tris <= max_tris:
        return
    # scans are split at every UV seam; weld first or Collapse stalls at ~40% (UVs live on loops, so they survive)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bm.to_mesh(obj.data)
    bm.free()
    mod = obj.modifiers.new("decimate", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = max_tris / tris
    mod.use_collapse_triangulate = True
    depsgraph = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), preserve_all_data_layers=True,
                                         depsgraph=depsgraph)
    obj.modifiers.remove(mod)
    old = obj.data
    obj.data = me
    me.name = old.name
    bpy.data.meshes.remove(old)


def _turn_out(obj):
    """Turn round the connected parts that enclose a negative volume: the source has them inside out."""
    from scipy import sparse
    me = obj.data
    co, tri, _loops, _mat = _triangles(me)
    # (parts are split at UV seams and hard edges: connected are corners in the same place)
    place = np.unique(np.round(co, 5), axis=0, return_inverse=True)[1].ravel()[tri]
    links = sparse.coo_matrix((np.ones(2 * len(tri)), (np.r_[place[:, 0], place[:, 1]], np.r_[place[:, 1], place[:, 2]])))
    links.resize((len(co), len(co)))
    part = sparse.csgraph.connected_components(links, directed=False)[1][place[:, 0]]
    n = part.max() + 1
    p = co[tri]
    mid = np.stack([np.bincount(part, p[:, :, k].mean(1), n) for k in range(3)], 1) / np.maximum(np.bincount(part, minlength=n), 1)[:, None]
    q = p - mid[part][:, None]
    volume = np.bincount(part, np.einsum("ij,ij->i", q[:, 0], np.cross(q[:, 1], q[:, 2])), n)
    polygon = np.empty(len(tri), np.int32)
    me.loop_triangles.foreach_get("polygon_index", polygon)
    wrong = np.unique(polygon[volume[part] < 0.0])
    if not len(wrong):
        raise RuntimeError(f"{obj.name}: no part of it is inside out")
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.reverse_faces(bm, faces=[bm.faces[i] for i in wrong.tolist()])
    bm.to_mesh(me)
    bm.free()
    if me.has_custom_normals:             # (they still point the old way: zero stands for the smooth normal)
        me.normals_split_custom_set([(0.0, 0.0, 0.0)] * len(me.loops))


def _faces_like(obj, verts, faces, loops, material):
    """A new object with the materials of `obj`: `faces` index `verts`, their UVs are those of the `loops` of obj's mesh."""
    me = obj.data
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    new = bpy.data.meshes.new(me.name + "_back")
    new.from_pydata(verts.tolist(), [], faces.tolist())
    for m in me.materials:
        new.materials.append(m)
    new.polygons.foreach_set("material_index", material.astype(np.int32))
    new.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
    new.uv_layers.new(name=me.uv_layers.active.name).data.foreach_set("uv", uv[loops].ravel())
    new.update()
    other = bpy.data.objects.new(obj.name + "_back", new)
    bpy.context.scene.collection.objects.link(other)
    return other


def _join_objects(obj, other):
    with bpy.context.temp_override(active_object=obj, selected_editable_objects=[obj, other], selected_objects=[obj, other]):
        bpy.ops.object.join()


def _triangles(me):
    """(vertices, triangles, their loops, their material numbers) of a mesh."""
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    co = np.empty(len(me.vertices) * 3, np.float64)
    me.vertices.foreach_get("co", co)
    tri, loops, mat = np.empty(n * 3, np.int32), np.empty(n * 3, np.int32), np.empty(n, np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    me.loop_triangles.foreach_get("loops", loops)
    me.loop_triangles.foreach_get("material_index", mat)
    return co.reshape(-1, 3), tri.reshape(-1, 3), loops.reshape(-1, 3), mat


def _line_sheets(obj, names, gap=0.002):
    """Cloth modelled as a single sheet is not drawn from behind: a second one, facing the other way, just under it."""
    co, tri, loops, mat = _triangles(obj.data)
    chosen = [i for i, m in enumerate(obj.data.materials) if m and any(x.lower() in m.name.lower() for x in names)]
    sel = np.isin(mat, chosen)
    if not sel.any():
        raise RuntimeError(f"{obj.name}: no faces of {names} to line")
    tri, loops, mat = tri[sel], loops[sel], mat[sel]
    n = np.cross(co[tri[:, 1]] - co[tri[:, 0]], co[tri[:, 2]] - co[tri[:, 0]])
    # one normal per place, so the seams of the sheet stay closed
    used, at = np.unique(np.round(co[tri.ravel()], 5), axis=0, return_inverse=True)
    normal = np.zeros((len(used), 3))
    np.add.at(normal, at.ravel(), np.repeat(n, 3, 0))
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    faces = at.reshape(-1, 3)[:, ::-1]
    _join_objects(obj, _faces_like(obj, used - gap * normal, faces, loops[:, ::-1], mat))


def _close_back(obj, depth):
    """Give the open scan of a rock face a back, so that it is a boulder from every side: a skin stretched across its rim,
    bulging `depth` metres and with the relief and the picture of the front. It has a third of the front's triangles."""
    from mathutils.bvhtree import BVHTree
    from scipy import sparse
    from scipy.sparse.linalg import splu
    co, tri, loops, mat = _triangles(obj.data)
    size = len(co)
    edges = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    pairs, uses = np.unique(np.sort(edges, 1), axis=0, return_counts=True)
    rim = np.zeros(size, bool)
    rim[pairs[uses == 1]] = True
    graph = sparse.coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), (size, size))
    graph = (graph + graph.T).tocsr()
    lap = (sparse.diags(np.asarray(graph.sum(1)).ravel()) - graph).tocsr()
    inner = np.flatnonzero(~rim)
    solve = splu(lap[inner][:, inner].tocsc()).solve
    skin, swell = co.copy(), np.zeros(size)
    skin[inner] = solve(-(lap[inner][:, np.flatnonzero(rim)] @ co[rim]))
    swell[inner] = solve(np.ones(len(inner)))
    swell = np.sqrt(np.clip(swell / swell.max(), 0.0, None))
    out = np.cross(co[tri[:, 1]] - co[tri[:, 0]], co[tri[:, 2]] - co[tri[:, 0]]).sum(0)
    out /= np.linalg.norm(out)
    height = co @ out
    relief = height - splu((sparse.identity(size) + 30.0 * lap).tocsc()).solve(height)
    back = skin - out * ((depth + relief) * swell)[:, None]
    # nowhere through the front
    front = BVHTree.FromPolygons(co.tolist(), tri.tolist())
    far = 10.0 * float(np.ptp(co, axis=0).max())
    for i in inner:
        hit = front.ray_cast(Vector(back[i] - far * out), Vector(out))[0]
        if hit is not None:
            back[i] -= out * max(0.0, back[i] @ out - (np.dot(hit, out) - 0.1 * depth * swell[i]))
    other = _faces_like(obj, back, tri[:, ::-1], loops[:, ::-1], mat)
    group = other.vertex_groups.new(name="inner")
    group.add(inner.tolist(), 1.0, "REPLACE")
    mod = other.modifiers.new("decimate", "DECIMATE")
    mod.ratio, mod.vertex_group, mod.vertex_group_factor = 0.33, "inner", 1000.0
    mod.use_collapse_triangulate = True
    depsgraph = bpy.context.evaluated_depsgraph_get()
    thin = bpy.data.meshes.new_from_object(other.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph)
    other.modifiers.clear()
    other.vertex_groups.clear()
    old, other.data = other.data, thin
    bpy.data.meshes.remove(old)
    _join_objects(obj, other)


def build_prop(name, whole=True):
    """Import + normalise the third-party asset mapped to catalog `name`. Returns the bpy object. whole=False: a rock scan
    without its "back", and not kept: what groundfit measures, so where the rocks lie does not depend on the back."""
    cached = _built.get(name) if whole else None
    if cached is not None:
        try:
            if cached.name in bpy.data.objects:
                return cached
        except ReferenceError:   # object was deleted (e.g. after an export)
            pass
    spec = registry()["props"][name]
    path = tp_path(spec["file"])
    objs = import_file(path)
    asset = name.replace("SM_", "")
    obj = _join_static(objs, name, spec.get("exclude", ()), spec.get("include", ()))
    for m in list(obj.modifiers):
        obj.modifiers.remove(m)
    if spec.get("turn_out"):
        _turn_out(obj)
    _decimate(obj, spec.get("max_tris"))
    _normalise(obj, spec)
    if spec.get("lined"):
        _line_sheets(obj, spec["lined"])
    if spec.get("back") and whole:
        _close_back(obj, spec["back"])
    if whole:
        extract_materials(obj, asset, spec)
        from . import trim
        trim.trim_prop(obj, name, os.path.join(TEX_OUT, asset))
    bpy.context.view_layer.update()   # refresh obj.dimensions / bounds after the mesh-level transforms
    if spec.get("outline"):
        add_outline(obj, spec["outline"])
        obj = bpy.context.view_layer.objects.get(name) or obj
        bpy.context.view_layer.update()
    if whole:
        _built[name] = obj
    return obj


def credits():
    """[(catalog name, credit line)] for CREDITS.md."""
    out = []
    for name, spec in registry()["props"].items():
        src = os.path.join(TP_DIR, os.path.dirname(spec["file"]), "SOURCE.txt")
        out.append((name, spec.get("credit", ""), src if os.path.exists(src) else None))
    return out
