"""What anybody sees at a glance and no rule about floors and walls covers: a barrel of three metres, a chair with its back
to the table, a lamp that blinds, a tree in the middle of the path. The measurements behind Tools/tests/test_world_sense.py.

As in placement.py every check takes what it is about as an argument, so that a test can put a fault into a copy.
"""

from __future__ import annotations

import re

import numpy as np

import engine
import island
import masters
import sight
import uvs
from placement import DOWN, PLANT, STONE, UP, number, slots

SOURCE = ("DuelAcademyIsland", "Source", "DuelAcademyIsland")
MANAGER = (*SOURCE, "Public", "DAIslandManager.h")

# ------------------------------------------------------------------------------ size and direction
# How much larger or smaller than its mesh a thing may be placed. (Pictures, mirrors and chandeliers come in sizes; what
# grows or was broken off by the weather comes in many.)
MADE, HUNG, GROWN = (0.55, 1.35), (0.55, 2.3), (0.25, 2.5)
HANGS = re.compile(r"SM_Int_(Painting|Mirror|Chandelier|Frame|Curtain)")
FIGURE = (0.8, 1.15)                                # and a person


def scales(world):
    """(mesh, place, scale (3,)) of everything that is placed: the scattered props, boats and wheels, people."""
    for a in world.of("DAInstancedScatter"):
        for t in a.instances[1]:
            yield a.instances[0].name, t.translation, tuple(t.scale3d)
    for a in world.actors:
        if a.kind in ("StaticMeshActor", "DAFloatingActor", "DASpinner"):
            part = next(p for p in a.parts.values() if p.kind == "StaticMeshComponent")
            yield part.calls["set_static_mesh"][0].name, a.location, tuple(a.scale)
        elif a.kind == "DAStudentNPC":
            yield "a person", a.location, tuple(c * a.props.get("body_scale", 1.0) for c in a.scale)


def odd_sizes(rows):
    """The rows of scales() that are out of proportion."""
    for mesh, place, scale in rows:
        lo, hi = FIGURE if mesh == "a person" else HUNG if HANGS.match(mesh) else GROWN if PLANT.match(mesh) or STONE.match(mesh) \
            or "Cairn" in mesh else MADE
        if not lo <= min(scale) <= max(scale) <= hi:
            yield mesh, place, scale


def sunk(world, place, by=0.0):
    """(item, cm, share of its height) of the trees that stand deeper in the land than their roots reach. by: cm to push all down."""
    land = place.part(world.mask & island.GROUND != 0)
    for mesh, items in place.groups(place.plant & place.seen):
        if "Tree" in mesh:
            at = place.matrix[items, 0] - by * UP
            r = land.rays(at + 3000 * UP, DOWN)
            deep = np.where(r.hit, r.point[:, 2] - at[:, 2], 0)
            share = deep / (world.meshes.bounds(mesh)[1][2] * place.matrix[items, 3, 2])
            yield from ((items[k], deep[k], share[k]) for k in np.flatnonzero(share > 0.08))


SEAT = re.compile(r"SM_Int_(\w*[Cc]hair|\w*Sofa\w*)$")
TABLE = re.compile(r"SM_(Int_)?(\w*Desk|RoundTableB?|DiningTable|CafeTable|LowTable|SmallTable|Table)$")


def from_tables(place, seats, matrix, near=60.0):
    """For each seat the angle (degrees) between where it faces, its local +y, and the middle of the table it stands at; nan for
    those that stand at none."""
    world = place.world
    tables = [k for mesh, items in place.groups(place.prop) if TABLE.match(mesh) for k in items]
    box = world.scene.bounds[np.sort(tables)].astype(float)
    at, best, angle = matrix[:, 0], np.full(len(seats), near), np.full(len(seats), np.nan)
    for lo, hi in box:
        gap = np.linalg.norm(np.maximum(np.maximum(lo - at, at - hi), 0)[:, :2], axis=1)
        k = np.flatnonzero((gap < best) & (np.abs(at[:, 2] - lo[2]) < 60))
        if len(k):
            way = ((lo + hi) / 2 - at[k])[:, :2]
            ahead = matrix[k, 2, :2]
            cos = (way * ahead).sum(1) / np.maximum(np.linalg.norm(way, axis=1) * np.linalg.norm(ahead, axis=1), 1e-6)
            best[k], angle[k] = gap[k], np.degrees(np.arccos(np.clip(cos, -1, 1)))
    return angle


# ------------------------------------------------------------------------------ what vanishes in the distance
MOST_SEEN = 0.045                                   # part of the way: 45 cm at 10 m, a thumb and a half at arm's length


def pops(world, groups):
    """(mesh, size as seen from where it is no longer drawn) of the scatter groups that vanish before one's eyes; and those that
    fade over too short a way. groups: (mesh, transforms, near, far)."""
    for mesh, transforms, near, far in groups:
        if far:
            lo, hi = np.array(world.meshes.bounds(mesh))
            size = float(np.linalg.norm(hi - lo)) * float(np.median([t.scale3d.z for t in transforms]))
            if size / far > MOST_SEEN or near <= 0 or far < 1.2 * near:
                yield mesh, f"drawn to {far / 100:.0f} m, where it still is {size / far:.3f} of the way high, fading from {near / 100:.0f} m"


# ------------------------------------------------------------------------------ light, air and sound
STRENGTH = (2.5, 500.0)                             # a lamp's intensity (without a unit) per square metre of its reach
PURE = 0.05                                         # a lamp has some of every colour


def lamps(world):
    """(place, intensity, reach in cm, colour) of every lamp."""
    for kind in ("PointLight", "SpotLight"):
        for a in world.of(kind):
            c = a.parts[f"{kind}Component"].calls
            col = c["set_light_color"][0]
            yield a.location, float(c["set_intensity"][0]), float(c["set_attenuation_radius"][0]), (col.r, col.g, col.b)


def odd_lamps(rows):
    for place, power, reach, colour in rows:
        strength = power / max(reach / 100, 0.01) ** 2
        if not STRENGTH[0] <= strength <= STRENGTH[1]:
            yield place, f"{power:g} for a reach of {reach / 100:.1f} m: {'dazzles' if strength > STRENGTH[1] else 'lights nothing'}"
        elif min(colour) < PURE:
            yield place, f"pure colour {colour}"


def weather(world):
    """What light and air are made of, from the level and, where the game sets it again every frame, from its header."""
    fog = world.of("ExponentialHeightFog")[0].parts["ExponentialHeightFogComponent"].props
    look = world.of("PostProcessVolume")[0].props["settings"].props
    game = {k: number(rf"float {k} = ([-\d.]+)f?;", *MANAGER) for k in ("SunIlluminance", "MoonIlluminance", "SkyLightDay", "SkyLightNight")}
    # (the engine takes both of the fog's numbers per 10 m; the way is level, at the height the fog starts from)
    return {"seen through 100 m of air": float(np.exp(-fog["fog_density"] / 1000 * 10000)), "fog falls off": fog["fog_height_falloff"],
            "exposure bias": look["auto_exposure_bias"], "exposure span": look["auto_exposure_max_brightness"] - look["auto_exposure_min_brightness"],
            "bloom": look["bloom_intensity"], "vignette": look["vignette_intensity"], **game}


FAIR = {"seen through 100 m of air": (0.75, 1.0), "fog falls off": (0.02, 1.0), "exposure bias": (-1.0, 1.5), "exposure span": (4.0, 20.0),
        "bloom": (0.0, 1.2), "vignette": (0.0, 0.4), "SunIlluminance": (3.0, 20.0), "MoonIlluminance": (0.1, 1.5),
        "SkyLightDay": (0.4, 2.5), "SkyLightNight": (0.4, 5.0)}


def foul(now):
    """The values of weather() no player would put up with."""
    return [f"{k}: {now[k]:g}, not {lo:g} to {hi:g}" for k, (lo, hi) in FAIR.items() if not lo <= now[k] <= hi]


def odd_sounds(rows):
    """rows: (place, name, reach in cm, volume). The nearest a player gets to a fall or a crowd is some metres."""
    for place, name, reach, volume in rows:
        if not 0.05 <= volume <= 1.5:
            yield place, name, f"volume {volume:g}"
        elif reach < 1000:
            yield place, name, f"heard within {reach / 100:.1f} m only"


def odd_materials(materials):
    """Window panes one cannot look through, and paint of a colour only a screen has."""
    for name, m in materials.items():
        glows = m["kind"] in ("lava", "emissive", "hologram", "beam")
        if m["kind"] == "glass" and not 0.05 <= m.get("opacity", 0.25) <= 0.6:
            yield name, f"glass with an opacity of {m['opacity']:g}"
        elif not glows and max(m["color"]) - min(m["color"]) > 0.93:
            yield name, f"pure colour {tuple(m['color'])}"


def grain(world):
    """(mesh, material, how much finer than usual) of every mesh slot of a tiled material: its texture coordinates per metre where
    the mesh is placed, as a multiple of the median of all meshes with that material (three at least)."""
    made, table, scale = masters.built()["materials"], sight.material_table(world), np.linalg.norm(world.matrix[:, 1], axis=1)
    rows = {}
    for number, (mesh, hulls) in enumerate(world.mesh_names):
        mine = [m for m in set(table[number].tolist()) - {-1} if made.get(world.material_names[m], {}).get("uv")
                and not isinstance(world.materials[world.material_names[m]].get("base"), str)]
        if hulls or not mine or mesh == "SM_SeaFloor":          # (it has its sand in huge waves, seen from far above)
            continue
        points, slot, uv = uvs.corners(world, mesh)
        size = float(np.median(scale[world.mesh_of == number]))
        for m in mine if uv is not None else ():
            part = np.isin(slot, np.flatnonzero(table[number] == m))
            lay = uvs.laid(points[part], uv[part], (1, 1)) if part.any() else None
            if lay and lay.area > 3000 and lay.dense > 0:
                rows.setdefault(world.material_names[m], []).append((mesh, lay.dense / size))
    for material, l in rows.items():
        if len(l) > 2:
            usual = float(np.median([d for _, d in l]))
            yield from ((mesh, material, d / usual) for mesh, d in l)


def odd_grain(rows, factor=1.6):
    for mesh, material, by in rows:
        if not 1 / factor <= by <= factor:
            yield f"{mesh}, {material}", f"the texture is {by:.2f} times as fine as on other things"


# ------------------------------------------------------------------------------ walls from outside
def round_houses(world, off=350.0, step=1100.0):
    """A person's eye all round every building, a few metres from its walls."""
    solid, out = island.SEEN | island.WALK | island.BUILDING, []
    for (lo, hi), mask in zip(world.scene.bounds.astype(float), world.mask):
        if mask & solid == solid and lo[2] > -20000 and hi[2] - lo[2] > 250 and (hi - lo).max() < 12000:
            x, y = (np.linspace(lo[k] - off, hi[k] + off, max(3, int((hi[k] - lo[k] + 2 * off) // step) + 1)) for k in (0, 1))
            out += [(a, b, hi[2] + 200) for a in x for b in (y[0], y[-1])] + [(a, b, hi[2] + 200) for b in y[1:-1] for a in (x[0], x[-1])]
    r = world.scene.rays(out, DOWN, mask=island.GROUND)
    p = r.point[r.hit & (r.point[:, 2] > -100)] + sight.EYE * UP
    way = np.vstack([np.eye(3), -np.eye(3)])
    r = world.scene.rays(np.repeat(p, 6, 0), np.tile(way, (len(p), 1)), mask=island.SEEN, opaque=True)
    inside = (r.hit & r.back).reshape(-1, 6).sum(1) >= 4         # (of a rock or a hedge)
    p = p[~inside & ~sight.roofed(world, p) & ~world.scene.closest(p, reach=30, mask=island.SEEN).hit]
    kept = np.empty((0, 3))
    for q in p[np.lexsort(np.round(p / 10 + 0.137).T)]:
        if not len(kept) or np.linalg.norm(kept - q, axis=1).min() > 400:
            kept = np.vstack([kept, q])
    return kept


def seen_through(world, eyes, odd):
    """(mesh and material, steradian in all, the eye that sees most, its direction) of walls, roofs and things that are not drawn
    from where one stands, as only their back is turned there. odd: of sight.survey()."""
    gone = sight.vanishing(world, odd)
    gone = sight.pick(gone, world.mask[gone.px["item"]] & (island.BUILDING | island.PROP) != 0)
    for what, (size, eye, d) in sight.groups(world, gone, sight.surface(world, gone)).items():
        yield what, size, eyes[eye], d


# ------------------------------------------------------------------------------ paths
class Path:
    """A path of Tools/dai/config.py, every metre: its middle, and its lanes 40 cm apart."""

    def __init__(self, world, line, width, paved):
        way = np.gradient(line, axis=0)
        side = np.stack([-way[:, 1], way[:, 0]], 1) / np.maximum(np.linalg.norm(way, axis=1), 1e-6)[:, None]
        self.world, self.line, self.paved = world, line, paved
        self.lane = np.arange(-(width * 50 - 60) // 40, (width * 50 - 60) // 40 + 1) * 40.0
        self.at = (line[:, None] + side[:, None] * self.lane[None, :, None]).reshape(-1, 2)

    def bare(self, scene=None):
        """Metres (from, to) of a paved path whose middle is not paved, two and more in a row; its ends run out."""
        scene = scene or self.world.scene
        r = scene.rays(np.column_stack([self.line, np.full(len(self.line), 60000.0)]), DOWN, mask=island.GROUND | island.BUILDING)
        bare = np.concatenate([[False], np.isin(slots(self.world, r), ("M_Terrain", "M_Soil", "")), [False]])
        bare[:3] = bare[-3:] = False
        start, end = np.flatnonzero(bare[1:] & ~bare[:-1]), np.flatnonzero(~bare[1:] & bare[:-1])
        return [(int(a), int(b)) for a, b in zip(start, end) if b - a >= 2]

    def bumps(self, scene=None):
        """(metre, cm) where the ground of the path rises or falls out of line from one metre to the next: more than 20 cm on a
        road, 40 on a trail. (Bridges and steps are left out.)"""
        r = (scene or self.world.scene).rays(np.column_stack([self.at, np.full(len(self.at), 60000.0)]), DOWN, mask=island.GROUND)
        plain = np.array([i >= 0 and self.world.items[i].mesh.startswith(("SM_Terrain", "SM_Road")) for i in r.item])
        z = np.where(plain, r.point[:, 2], np.nan).reshape(len(self.line), -1)
        off = np.abs(z[1:-1] - (z[:-2] + z[2:]) / 2)
        off[np.isnan(off)] = 0                                   # (and beside a bridge the land falls away)
        near = np.isnan(z).any(1)
        near = np.convolve(near, np.ones(13), "same")[1:-1] > 0
        worst = np.where(near, 0, off.max(1))
        return [(int(k) + 1, float(worst[k])) for k in np.flatnonzero(worst > (20 if self.paved else 40))]

    def in_the_way(self, scene=None):
        """{item: a place} of the props that stand between knee and head on the path, not only at its edge."""
        scene = scene or self.world.scene
        g = scene.rays(np.column_stack([self.at, np.full(len(self.at), 60000.0)]), DOWN, mask=island.GROUND)
        foot = g.point[g.hit]
        c = scene.closest(foot + 50 * UP, foot + 170 * UP, reach=15, mask=island.WALK)
        prop = c.hit & ((self.world.mask[c.item] & island.PROP) != 0)
        return {int(i): foot[k] for k, i in reversed([(k, c.item[k]) for k in np.flatnonzero(prop)])}


# ------------------------------------------------------------------------------ the water one swims in
def channels(world):
    """{name: (N, 3)}: the middle of the rivers and arms of the lake as the game knows them (ADAIslandManager::AddRiver)."""
    calls = world.of("DAIslandManager")[0].calls["add_river"]
    return {name: np.array(flat, float).reshape(-1, 4)[:, :3] for name, flat in (calls if isinstance(calls, list) else [calls])}


def beside_the_drawn(world, points):
    """How far the water that is drawn lies over that of the game at each point (cm); nan where none is drawn."""
    r = world.scene.rays(points + 500 * UP, DOWN, mask=island.WATER, far=1500)
    return np.where(r.hit, 500 - r.distance, np.nan)


# ------------------------------------------------------------------------------ people, doors and wheels
def wobbles(box, axis):
    """Whether something of this box ((2, 3), from its pivot) would not turn like a wheel about the axis (3,) through the pivot."""
    across = [k for k in range(3) if abs(axis[k]) < 0.5]
    half = np.abs(box[:, across])
    return len(across) != 2 or half.max() - half.min() > 0.05 * half.max()


def noses(place, points, yaw, still):
    """(number, cm) of the people who stand still with a wall before their face and room behind them."""
    a = np.radians(yaw)
    d = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
    front, back = (place.firm.rays(points + 60 * UP, s * d, far=1000, opaque=True).distance for s in (1, -1))
    return [(k, front[k]) for k in np.flatnonzero(still & (front < 90) & (back > 1.5 * front + 60))]


def off_the_door(doors, points):
    """The way from each point to the nearest door (cm, seen from above, on its storey)."""
    d = points[:, None] - doors[None]
    d[np.abs(d[..., 2]) > 250] = np.inf
    return np.linalg.norm(d[..., :2], axis=2).min(1)


def rooms():
    """The boxes of the inner rooms, which have no doors."""
    data = engine.REPO / "DuelAcademyIsland" / "Content" / "Data" / "World" / "interiors.json"
    import json
    return [np.array(c["bounds_ue"], float).reshape(2, 3) for c in json.loads(data.read_text(encoding="utf-8"))["cells"]]
