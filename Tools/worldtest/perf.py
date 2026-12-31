"""What one frame of the game's own C++ costs on the finished island, counted instead of timed.

    python Tools/worldtest/perf.py                      # the table for some places, by day and at dusk
    python Tools/worldtest/perf.py --json out.json

The real game code runs in the C++ host (gamehost.py) with every actor of the level that ticks: students, doors, effects,
birds, the clock. Counted per frame: actor and component ticks, traces and capsule sweeps, transform updates, turns of the
sun and the moon (each one throws the cached shadow maps away), light changes, particle instances sent to the GPU, material
parameter writes. The counts do not depend on the machine, so they can be compared between two versions of the code; the
milliseconds of the host are printed as well, but they are those of the stand-in engine, not of Unreal.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gamehost  # noqa: E402
import island  # noqa: E402

KINDS = (*gamehost.Game.PLACED, "DAEmitter")
# (name, a spot on the ground, hour): the busy places, a quiet one, and the middle of the evening's lights
PLACES = (("plaza, afternoon", (0.0, -5800.0, 3600.0), 16.25), ("plaza, dusk", (0.0, -5800.0, 3600.0), 18.2),
          ("plaza, night", (0.0, -5800.0, 3600.0), 23.0))


def spots(isle):
    """The fixed places and one far away from everybody: where the island's first and last player start stand."""
    out = list(PLACES)
    starts = [a for a in isle.actors if a.kind == "PlayerStart"]
    if starts:
        at = min(starts, key=lambda a: -abs(a.location.x) - abs(a.location.y)).location
        out.append(("player start farthest out", (at.x, at.y, at.z - 92.0), 16.25))
    return out


def measure(isle, place, hour, frames=600, settle=120, dt=1 / 60, kinds=KINDS):
    """{what: per frame} at one place, after the world has settled."""
    game = gamehost.Game(isle, kinds)
    game.player(place)
    game.call("manager", id=game.manager, call="set_hour", hour=hour)
    game.tick(dt, settle)
    began = time.perf_counter()
    out = game.work(dt, frames)
    out["host_ms"] = (time.perf_counter() - began) * 1000 / frames
    return out


def table(rows):
    names = list(rows[0][1])
    lines = [f"{'per frame':28s}" + "".join(f"{n.replace('_', ' '):>17s}" for n in names)]
    return "\n".join(lines + [f"{place:28s}" + "".join(f"{r[n]:17,.2f}" for n in names) for place, r in rows])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--frames", type=int, default=600)
    p.add_argument("--json", type=Path)
    args = p.parse_args()
    isle = island.load()
    rows = [(name, measure(isle, at, hour, args.frames)) for name, at, hour in spots(isle)]
    print(table(rows))
    if args.json:
        args.json.write_text(json.dumps(dict(rows), indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
