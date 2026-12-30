"""Which facts about a mesh (meshfacts.py) are faults. Every rule in one place, so that the test of the island and the tests
with planted faults ask the same questions.

    for rule, what, detail in meshfaults.faults(name, entry, facts, made, palette, seen=..., exact_uvs=...): ...
"""

from __future__ import annotations

from findings import Nearly

RULES = {
    "numbers": "a coordinate is not a number, or a triangle names a corner or a material slot that does not exist",
    "empty": "a mesh or a part of it without triangles, or a slot no triangle uses: a draw call for nothing",
    "thin": "more than THIN of the triangles are lines, which the importer throws away: the exporter is broken",
    "flicker": "two triangles of different materials lie in the very same place and fight for every pixel",
    "normals": "the light falls on the wrong side of a one-sided surface, or normals are missing or have no length",
    "uv missing": "a material reads texture coordinates the mesh does not have",
    "uv collapsed": "a texture is stretched to streaks because the triangle has no size in it",
    "uv torn": "texture coordinates so far from 0 that Unreal's 16-bit copy of them shifts the texture from corner to corner",
    "colours missing": "a material reads vertex colours the mesh does not have",
    "slot": "a slot name that is not in the palette: the default grey checker",
    "slots": "more slots than SLOTS: each is a draw call of its own",
    "nanite": "a translucent or water material on a Nanite mesh, which Unreal refuses to draw properly",
    "names": "Unreal knows a hull only by UCX_<mesh>_<number>; any other name is a visible box, or no collision",
    "hull": "a hull with a hole, inside out, or so dented that the convex hull Unreal makes of it is another shape",
    "hull missing": "something as big as furniture has no hull, although it is meant to stop people",
    "walk through": "a solid part sticks out of the hulls at body height: people walk through it",
    "invisible wall": "a hull reaches far beyond what is seen: people stop at nothing",
    "hole": "from the side, from above or (over head height) from below one looks through the back of a one-sided face",
    "inside out": "the near side of a thin wall is turned away, so its far side is drawn in its place",
    "pivot": "the origin is not where the placing scripts expect it: the prop would stand beside its place, or in the ground",
    "size": "a prop bigger than a tall tree or smaller than an apple: a wrong unit",
    "triangles": "more triangles than anything of its kind needs",
}
THIN, SLOTS = 0.3, 64
# most triangles by kind of mesh: (without Nanite, with it)
MOST = {"Props": (30_000, 60_000), "Doors": (2_000, 2_000), "Characters": (5_000, 60_000), "Roads": (30_000, 60_000),
        "Terrain": (40_000, 40_000), "Water": (1_100_000, 0), "Locations": (100_000, 1_000_000)}


def over(rule, what, value, limit, detail):
    """A fault if a measured value is over its limit; from 80 % of it on one that keeps an accepted finding alive, since samples
    and percentages come out a little different with every export."""
    if value > limit:
        yield rule, what, detail
    elif value > 0.8 * limit:
        yield rule, what, Nearly(detail)


def faults(name, entry, f, made, palette, collides=False, seen=True, exact_uvs=False):
    """(rule, what, detail) of every fault. entry: of assets.json; made: masters.built()["materials"]; collides: whether it is
    placed to stop people; seen: whether it is ever drawn; exact_uvs: mesh_rules.needs_exact_uvs()."""
    folder = entry["folder"].split("/")[0]
    if not f["seen"]:
        yield "empty", name, "no visible part"
        return
    for s in f["seen"]:
        if s["bad_numbers"] or s["bad_index"] or s["bad_slot"]:
            yield "numbers", name, f"{s['bad_numbers']} index {s['bad_index']} slot {s['bad_slot']}"
            return
        if not s["tris"]:
            yield "empty", name, "a part without triangles"
            return
    tris = sum(s["tris"] for s in f["seen"])
    names = f["slots"]
    for n in f["names"]:
        tail = n[len(name) + 5:] if n.startswith(f"UCX_{name}_") else None
        if n != name and not (tail and tail.isdigit()):
            yield "names", f"{name}: {n}", ""
    for n in names:
        if n not in palette or n not in made:
            yield "slot", f"{name}: {n}", "not in materials.json"
    looks = [made.get(n, {"two_sided": False, "see_through": False, "uv": [], "colours": False}) for n in names]
    kinds = [palette.get(n, {"kind": "opaque"}) for n in names]
    lit = [not m["two_sided"] and k["kind"] != "outline" for m, k in zip(looks, kinds)]
    if len(names) > SLOTS:
        yield "slots", name, f"{len(names)} slots"
    for n, m in zip(names, looks):
        if entry.get("nanite") and m["see_through"]:
            yield "nanite", f"{name}: {n}", ""
        if m["colours"] and not f["colours"]:
            yield "colours missing", f"{name}: {n}", ""
        if m["uv"] and max(m["uv"]) >= f["uv_sets"]:
            yield "uv missing", f"{name}: {n}", f"reads set {max(m['uv'])}, the mesh has {f['uv_sets']}"
    if not f["normals"]:
        yield "normals", name, "none in the file"
    at = 0
    for s in f["seen"]:
        mine = range(at, at + len(s["slot_area"]))
        at += len(s["slot_area"])
        if s["thin"] > max(8, THIN * s["tris"]):
            yield "thin", name, f"{s['thin']} of {s['tris']}"
        if s["repeats"][1]:
            yield "flicker", name, f"{s['repeats'][1]} pairs"
        if s.get("short_normals", 0) > max(50, 0.03 * s["tris"]):
            yield "normals", name, f"{s['short_normals']} triangles with normals of no length"
        for k, i in enumerate(mine):
            if i >= len(names):
                continue
            area, what = s["slot_area"][k], f"{name}: {names[i]}"
            if not s["slot_tris"][k]:
                yield "empty", what, "a slot without triangles"
                continue
            if lit[i] and f["normals"]:
                yield from over("normals", what, s["against"][k], 0.05 * area, f"{s['against'][k] / max(area, 1e-9):.0%} of its surface is lit from behind")
            if not seen or not looks[i]["uv"] or "flat_uv" not in s:
                continue
            # (a low-poly model may take a whole face's colour from one spot of its own texture)
            yield from over("uv collapsed", what, s["flat_uv"][k], (0.5 if kinds[i].get("base") else 0.03) * area,
                            f"{s['flat_uv'][k] / max(area, 1e-9):.0%} of its surface")
            if not entry.get("nanite") and not exact_uvs:
                yield from over("uv torn", what, s["torn_uv"][k], max(1e4, 0.1 * area), f"{s['torn_uv'][k] / 1e4:.1f} m2, {s['torn_uv'][k] / max(area, 1e-9):.0%}")
    most = MOST[folder][bool(entry.get("nanite"))]
    if tris > most:
        yield "triangles", name, f"{tris}, at most {most}"
    lo = [min(s["box"][0][k] for s in f["seen"]) for k in range(3)]
    hi = [max(s["box"][1][k] for s in f["seen"]) for k in range(3)]
    size = [b - a for a, b in zip(lo, hi)]
    hangs = hi[2] < 2.0 and lo[2] < -20.0
    # ---- collision
    for h in f["hulls"]:
        if h["bad"] or h["open_edges"] or h["volume"] <= 0:
            yield "hull", f"{name}: {h['name']}", f"open edges {h.get('open_edges')}, volume {h.get('volume')}"
        else:
            yield from over("hull", f"{name}: {h['name']}", h["dent"], max(3.0, 0.02 * max(b - a for a, b in zip(*h["box"]))), f"dents of {h['dent']:.0f} cm")
    if collides and entry["collision"] == "simple" and not f["hulls"] and min(size) > 60.0 and not hangs:
        yield "hull missing", name, f"{size[0]:.0f} x {size[1]:.0f} x {size[2]:.0f} cm"
    if f["fit"]:
        (_, out, _), (_, away, _) = f["fit"]
        yield from over("walk through", name, out, 40.0, f"{out:.0f} cm (95 % of the surface is nearer)")
        yield from over("invisible wall", name, away, 60.0, f"{away:.0f} cm (95 % of the hull is nearer)")
    # ---- shell
    if f["shell"]:
        for (hole, turned), where in zip(f["shell"], ("side or top", "below")):
            yield from over("hole", f"{name} from {where}", hole, 0.06, f"{hole:.0%} of its outline")
            yield from over("inside out", f"{name} from {where}", turned, 0.06, f"{turned:.0%} of its outline")
    # ---- where it stands
    if folder == "Doors":
        wide, high = map(int, name.rsplit("_", 1)[1].split("x"))
        if abs(lo[0]) > 2.0 or abs(hi[0] - wide) > 2.0 or abs(hi[2] - high) > 2.0 or not 0 <= lo[2] < 3 or abs(lo[1] + hi[1]) > 3.0:
            yield "pivot", name, f"{lo} .. {hi}: a leaf runs from its hinge at 0 to its width"
    elif folder == "Props":
        if any(lo[k] > 0.05 * size[k] or hi[k] < -0.05 * size[k] for k in (0, 1)):
            yield "pivot", name, f"the origin is outside of it: {lo} .. {hi}"
        if not hangs and not -max(15.0, 0.35 * size[2]) <= lo[2] <= 2.0:
            yield "pivot", name, f"its foot is at {lo[2]:.0f} cm"
        if not 5.0 <= max(size) <= 2000.0:
            yield "size", name, f"{max(size):.0f} cm"
