"""The places the island is looked at from: the shots of the camera tour (Tools/tour/*.json), the scene cameras of
anchors.json, the four directions from every fast-travel arrival, and every place with buildings from four sides."""

from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np

import engine
import island
import render

TOUR = engine.REPO / "Tools" / "tour"


@dataclass(frozen=True, eq=False)
class View:
    name: str
    eye: np.ndarray
    axes: np.ndarray
    fov: float


def ground(world, x, y, z=60000.0, mask=island.TRACE):
    """Height of what stands under a point."""
    r = world.scene.rays([[x, y, z]], (0, 0, -1), mask=mask)
    return z - float(r.distance[0]) if r.hit[0] else 0.0


def tour(world):
    seen = {}
    for name in ("areas", "water", "perf"):
        for shot in json.loads((TOUR / f"{name}.json").read_text(encoding="utf-8"))["shots"]:
            if shot["name"] in seen or "gait" in shot:
                continue
            x, y, z = shot["pos"]
            if shot.get("above_ground"):
                z += ground(world, x, y, mask=island.TRACE | island.WATER)     # (UDATourSubsystem::SurfaceZ: also over water)
            seen[shot["name"]] = View(shot["name"], np.array([x, y, z], float), render.camera(shot["yaw"], shot.get("pitch", 0.0)),
                                      shot.get("fov", 75.0))
    return list(seen.values())


def anchors(world):
    out = []
    for a in world.of("DASceneAnchor"):
        if a.props.get("kind") != "DASceneAnchorKind.CAMERA":
            continue
        eye = np.array(list(a.location))
        target = a.props.get("look_at_target")
        axes = render.look_at(eye, list(target)) if target else render.camera(a.rotation.yaw, a.rotation.pitch)
        out.append(View("scene_" + a.props["anchor_id"], eye, axes, a.props["fov"]))
    return out


def arrivals(world, indoors=None):
    """indoors: only those of the rooms (locations inside another one), or only those of the places."""
    out = []
    for z in world.of("DALocationVolume"):
        if indoors is not None and bool(z.props["parent_id"]) != indoors:
            continue
        eye = np.array(list(z.props["spawn_location"])) + (0, 0, 60.0)
        for turn in (0, 90, 180, 270):
            out.append(View(f"arrive_{z.props['location_id']}_{turn}", eye, render.camera(z.props["spawn_yaw"] + turn, -4.0), 75.0))
    return out


def around(world):
    """Every place with buildings from four sides, from a rise: roofs and backs that nobody walks past every day."""
    out = []
    lo, hi = world.scene.bounds[:, 0].astype(float), world.scene.bounds[:, 1].astype(float)
    building = (world.mask & (island.BUILDING | island.SEEN)) == (island.BUILDING | island.SEEN)
    building &= lo[:, 2] > -20000                              # (the interior cells lie far below the island)
    folder = np.array([world.meshes.entry[i.mesh]["folder"] for i in world.items])
    for name in sorted(set(folder[building])):
        mine = building & (folder == name)
        a, b = lo[mine].min(0), hi[mine].max(0)
        centre, half = (a + b) / 2, np.linalg.norm((b - a)[:2]) / 2
        for turn in (30, 120, 210, 300):
            d = np.array(engine.axes((0.0, turn, 0.0))[0])
            eye = centre + d * (half * 1.1 + 500)
            eye[2] = max(ground(world, eye[0], eye[1]) + 600, centre[2] + half * 0.6)
            out.append(View(f"around_{name.split('/')[-1]}_{turn}", eye, render.look_at(eye, centre), 75.0))
    return out


def every(world):
    return tour(world) + anchors(world) + arrivals(world) + around(world)
