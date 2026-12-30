"""The places the island is looked at from: the shots of the camera tour (Tools/tour/*.json), the scene cameras of
anchors.json, and the four directions from every fast-travel arrival."""

from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np

import engine
import island
import render

TOUR = engine.REPO / "Tools" / "tour"


@dataclass(frozen=True)
class View:
    name: str
    eye: np.ndarray
    axes: np.ndarray
    fov: float


def ground(world, x, y, z=60000.0):
    """Height of what stands under a point."""
    r = world.scene.rays([[x, y, z]], (0, 0, -1), mask=island.TRACE)
    return z - float(r.distance[0]) if r.hit[0] else 0.0


def tour(world):
    seen = {}
    for name in ("areas", "water", "perf"):
        for shot in json.loads((TOUR / f"{name}.json").read_text(encoding="utf-8"))["shots"]:
            if shot["name"] in seen or "gait" in shot:
                continue
            x, y, z = shot["pos"]
            if shot.get("above_ground"):
                z += ground(world, x, y)                       # (as UDATourSubsystem does)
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


def arrivals(world):
    out = []
    for z in world.of("DALocationVolume"):
        eye = np.array(list(z.props["spawn_location"])) + (0, 0, 60.0)
        for turn in (0, 90, 180, 270):
            out.append(View(f"arrive_{z.props['location_id']}_{turn}", eye, render.camera(z.props["spawn_yaw"] + turn, -4.0), 75.0))
    return out


def every(world):
    return tour(world) + anchors(world) + arrivals(world)
