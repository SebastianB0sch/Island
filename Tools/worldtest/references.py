"""Does every id lead somewhere? The actors of the built level name one another (a door its other side, a zone its parent),
and the story, the music and the C++ name actors. A name that leads nowhere is no error in the game: the camera stays where
it was, the music does not change, the door does nothing.

    for rule, what, detail in references.faults(actors, data(), cpp_ids()): ...
    for rule, what, detail in references.lost(layout, world_data, actors): ...
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "DuelAcademyIsland" / "Content" / "Data"
SOURCE = REPO / "DuelAcademyIsland" / "SourceAssets"
STORY = REPO / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland" / "Private" / "DAStorySubsystem.cpp"

IDS = {"DASceneAnchor": "anchor_id", "DAInteriorPortal": "portal_id", "DANpcSpawnPoint": "spawn_point_id",
       "DALocationVolume": "location_id"}
RULES = {
    "id": "an id that is empty or belongs to two actors: the game takes whichever it finds first",
    "portal": "a door into a room that leads nowhere, into another room, or far from its other side",
    "zone": "a place on the map whose parent does not exist",
    "cast": "a person whose figure is not among the imported ones: a grey dummy",
    "anchor": "the story sends a camera or a person to a mark that is not in the level",
    "place": "the story, the timetable or the spawn table names a zone, a room or an event that does not exist",
    "music": "a zone without its music, or music for a zone, a track or a file that does not exist",
}
LOST = {"lost": "a line of the layout that did not become an actor (the builder skips some of them without a word)",
        "kind": "a kind the C++ does not know: the builder quietly makes something else of it"}
REACH = 700.0                                       # the furthest a portal may set the player down from its other side, cm


def data():
    """The files that name actors: {name: content}, scenes and schedules joined."""
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    return {"scenes": {k: s for p in sorted((CONTENT / "Story" / "scenes").glob("*.json")) for k, s in read(p)["scenes"].items()},
            "events": read(CONTENT / "Story" / "events.json")["events"],
            "schedules": {k: n for p in sorted((CONTENT / "Story" / "schedules").glob("*.json")) for k, n in read(p)["npcs"].items()},
            "rooms": read(CONTENT / "Story" / "day_flow.json")["morning"]["rooms"],
            "music": read(CONTENT / "Audio" / "music.json"), "spawns": read(CONTENT / "World" / "spawns.json")["spawns"],
            "cells": [c["id"] for c in read(CONTENT / "World" / "interiors.json")["cells"]],
            "cast": [c["name"] for c in read(SOURCE / "Data" / "cast.json")["meshes"].values()],
            "sounds": sorted(p.stem for p in (SOURCE / "Audio").glob("*.*"))}


def cpp_rooms(text=None):
    """(anchor, interior) of the bedrooms built into DAStorySubsystem.cpp."""
    text = STORY.read_text(encoding="utf-8-sig") if text is None else text
    found = re.findall(r'AddRoom\(TEXT\("\w+"\), TEXT\("(\w+)"\), TEXT\("(\w+)"\)', text)
    if len(found) < 3:
        raise ValueError("AddRoom(...) is no longer found in DAStorySubsystem.cpp")
    return found


def _anchors_in(value, where):
    """(anchor, place in the file) of every anchor a scene, event or timetable names, at any depth."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ("anchor", "camera_anchor") and isinstance(v, str) and v:
                yield v, f"{where}.{k}"
            elif k == "required_anchors":
                yield from ((a, f"{where}.{k}") for a in v)
            else:
                yield from _anchors_in(v, where)
    elif isinstance(value, list):
        for v in value:
            yield from _anchors_in(v, where)


def faults(actors, d, rooms):
    """(rule, what, detail) of everything that leads nowhere."""
    by_id = {}
    for kind, field in IDS.items():
        named = defaultdict(list)
        for a in actors:
            if a.kind == kind:
                named[str(a.props.get(field) or "").lower()].append(a)            # (the C++ compares without case)
        by_id[kind] = {k: v[0] for k, v in named.items() if k}
        for k, v in named.items():
            if not k or len(v) > 1:
                yield "id", f"{kind} {k or '(empty)'}", f"{len(v)} actors: {', '.join(a.label for a in v[:4])}"
    anchors, portals, zones = by_id["DASceneAnchor"], by_id["DAInteriorPortal"], by_id["DALocationVolume"]
    cells, events = {c.lower() for c in d["cells"]}, {e["id"] for e in d["events"]}

    for name, p in portals.items():
        other = portals.get(p.props["target_portal_id"].lower())
        if other is None:
            yield "portal", name, f"its other side {p.props['target_portal_id']!r} does not exist"
            continue
        if other.props["target_portal_id"].lower() != name:
            yield "portal", name, f"{other.props['portal_id']} does not lead back"
        if p.props["interior_id"].lower() not in cells or p.props["interior_id"] != other.props["interior_id"]:
            yield "portal", name, f"leads to {p.props['interior_id']!r}, its other side to {other.props['interior_id']!r}"
        far = sum(c * c for c in p.props["target_location"] - other.location) ** 0.5
        if far > REACH:
            yield "portal", name, f"sets the player down {far:.0f} cm from {other.props['portal_id']}"
    for name, z in zones.items():
        seen, at = {name}, z
        while up := at.props["parent_id"].lower():
            if up not in zones or up in seen:
                yield "zone", name, f"parent {up!r} " + ("does not exist" if up not in zones else "is its own child")
                break
            seen.add(up)
            at = zones[up]
    for a in actors:
        if (figure := a.props.get("cast_mesh")) and figure not in d["cast"]:
            yield "cast", f"{a.label}: {figure}", ""

    named = [(a, f"scene {k}{w}") for k, s in d["scenes"].items() for a, w in _anchors_in(s, "")]
    named += [(a, f"event {e['id']}{w}") for e in d["events"] for a, w in _anchors_in(e, "")]
    named += [(a, f"timetable of {k}{w}") for k, n in d["schedules"].items() for a, w in _anchors_in(n, "")]
    named += [(r["anchor"], f"bedroom {k}") for k, r in d["rooms"].items()] + [(a, "bedroom in the C++") for a, _ in rooms]
    for anchor, where in named:
        if anchor.lower() not in anchors:
            yield "anchor", f"{where}: {anchor}", ""

    places = [(s["location"], f"scene {k}") for k, s in d["scenes"].items() if s.get("location")]
    places += [(e["location"], f"timetable of {k}") for k, n in d["schedules"].items() for e in n["entries"]]
    places += [(n["home_location"], f"home of {k}") for k, n in d["schedules"].items() if n.get("home_location")]
    places += [(e["location"], f"event {e['id']}") for e in d["events"] if e.get("location")]
    places += [(s["zone_id"], f"spawn {s['id']}") for s in d["spawns"]]
    for place, where in places:
        if place.lower() not in zones:
            yield "place", f"{where}: zone {place}", ""
    inside = [(r["interior_id"], f"bedroom {k}") for k, r in d["rooms"].items()] + [(i, "bedroom in the C++") for _, i in rooms]
    inside += [(s["interior_id"], f"spawn {s['id']}") for s in d["spawns"] if s.get("interior_id")]
    for room, where in inside:
        if room.lower() not in cells:
            yield "place", f"{where}: room {room}", ""
    for s in d["spawns"]:
        if s.get("event_override") and s["event_override"] not in events | {"tutorial_duel"}:
            yield "place", f"spawn {s['id']}: event {s['event_override']}", ""

    m = d["music"]
    for table, known in (("zones", zones), ("sublocations", zones), ("interiors", cells)):
        for name in m[table]:
            if name.lower() not in known:
                yield "music", f"{table}: {name}", "nothing in the level is called that"
    for name, z in zones.items():
        if not z.props["parent_id"] and name not in m["zones"]:
            yield "music", f"zone {name}", "has no track"
    for name in sorted(cells - {n.lower() for n in m["interiors"]}):
        yield "music", f"room {name}", "has no track"
    used = {m[k] for k in ("default_track", "title_track", "duel_track")}
    used |= {t for k in ("zones", "sublocations", "interiors", "cues") for t in m[k].values() if not t.startswith("@")}
    for track in sorted(used | set(m["tracks"])):
        if track not in m["tracks"] or track not in d["sounds"]:
            yield "music", f"track {track}", "is not in the table" if track not in m["tracks"] else "has no file"


def lost(layout, world, actors):
    """What of the layout (with the dressing merged in) and of Data/World ({file: list}) did not become an actor."""
    have = Counter(a.kind for a in actors)
    hooks = sum(a.kind == "DAInteractable" and a.folder == "Gameplay/story" for a in actors)
    spots = sum(bool(light.get("spot")) for light in layout["lights"])
    special = Counter(s["kind"] for s in layout["specials"])
    want = {"StaticMeshActor": len(layout["static"]), "DAFloatingActor": len(layout["floating"]), "SpotLight": spots,
            "PointLight": len(layout["lights"]) - spots, "TextRenderActor": len(layout["texts"]), "DADoor": len(layout["doors"]),
            "DALocationVolume": len(layout["zones"]), "DAInteractable": len(layout["interacts"]) + hooks,
            "DAEmitter": len(layout["emitters"]), "DAAmbientSound": len(layout["audio"]), "DAStudentNPC": len(layout["npcs"]),
            "DAInstancedScatter": len(layout["instances"]), "DASceneAnchor": len(world["anchors"]),
            "DAInteriorPortal": len(world["portals"]), "DANpcSpawnPoint": len(world["spawns"]),
            "NavMeshBoundsVolume": len(world["cells"]), "DABirdFlock": special["birds"], "DASpinner": special["spinner"],
            "DALighthouseBeam": special["lighthouse_beam"], "DAIslandManager": 1, "DANpcDirector": 1, "PlayerStart": 1}
    for kind, n in want.items():
        if have[kind] != n:
            yield "lost", kind, f"{n} in the data, {have[kind]} in the level"
    for kind in set(special) - {"birds", "spinner", "lighthouse_beam", "waterfall"}:
        yield "kind", f"special {kind}", "nothing is made of it"
    stood = sum(len(a.instances[1]) for a in actors if a.instances)
    if stood != sum(len(g["items"]) for g in layout["instances"].values()):
        yield "lost", "scattered props", f"{stood} stand"

    def member(text):
        return re.sub(r"\W", "_", str(text)).upper()
    # the two lists run side by side as long as nothing was lost
    pairs = [("emitters", "DAEmitter", "kind", "kind"), ("npcs", "DAStudentNPC", "dorm", "dorm"),
             ("interacts", "DAInteractable", "kind", "kind")]
    for key, kind, field, prop in pairs:
        made = [a for a in actors if a.kind == kind and a.folder != "Gameplay/story"]
        for e, a in zip(layout[key], made):
            if a.props[prop].split(".")[1] != member(e[field]):
                yield "kind", f"{kind} {e[field]}", f"became {a.props[prop]} ({e.get('title') or e.get('name') or a.label})"
    for key, kind, field in (("anchors", "DASceneAnchor", "kind"), ("spawns", "DANpcSpawnPoint", "dorm")):
        for e, a in zip(world[key], [a for a in actors if a.kind == kind]):
            if a.props[field].split(".")[1] != member(e.get(field, a.props[field].split(".")[1])):
                yield "kind", f"{kind} {e[field]}", f"became {a.props[field]} ({e['id']})"
    flocks = [s for s in layout["specials"] if s["kind"] == "birds"]
    for e, a in zip(flocks, [a for a in actors if a.kind == "DABirdFlock"]):
        if a.props["kind"].split(".")[1] != member(e["props"].get("kind", "gull")):
            yield "kind", f"DABirdFlock {e['props']['kind']}", f"became {a.props['kind']}"
