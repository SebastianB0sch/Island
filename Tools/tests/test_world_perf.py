"""What a frame of the game's own C++ asks of the engine, on the whole island (Tools/worldtest/perf.py)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cxx  # noqa: E402

NO_HOST = None if cxx.compiler() else "no C++ compiler: the game's code cannot be built"
if NO_HOST is None and Path(str(cxx.compiler())).stem.lower() == "cl":
    NO_HOST = "the host of the game's code needs clang++ or g++ (MSVC's own compiler is not supported)"
if NO_HOST is None:
    sys.path.insert(0, str(HERE.parent / "worldtest"))
    import gamehost
    import island
    import perf

PLAZA = (0.0, -5800.0, 3600.0)


@unittest.skipIf(NO_HOST, NO_HOST)
class FrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.isle = island.load()

    def test_a_frame_at_the_plaza_stays_cheap(self):
        """Before the distance levels: 1,022 actor ticks, 286 rays, 368 moves, 2 sun turns and 1,882 particle uploads."""
        work = perf.measure(self.isle, PLAZA, 16.25, frames=300)
        for what, most in dict(actor_ticks=160, component_ticks=40, rays=40, sweeps=4, moves=110, sun_turns=0.2,
                               instance_uploads=300, material_writes=0.5, light_changes=0.1).items():
            self.assertLess(work[what], most, what)

    def test_lamps_come_on_over_some_seconds(self):
        """586 lamps in one frame were a hitch every dusk."""
        game = gamehost.Game(self.isle, ("DAIslandManager", "DirectionalLight", "PointLight", "SpotLight", "SkyLight"))
        game.player(PLAZA)
        game.call("manager", id=game.manager, call="set_hour", hour=17.9)
        game.tick(1 / 60, 2)
        most = total = 0
        for _ in range(60 * 60):
            now = game.work(1 / 60, 1)["light_changes"]
            most, total = max(most, now), total + now
        self.assertGreater(total, 400)                     # (they did come on)
        self.assertLess(most, 12)

    def test_the_sun_turns_in_steps_nobody_sees(self):
        """Each step is less than a third of the sun's own disc (0.53 degrees), by day and by night."""
        game = gamehost.Game(self.isle, ("DAIslandManager", "DirectionalLight", "SkyLight"))
        game.player(PLAZA)
        last, widest, turns = None, 0.0, 0
        game.call("manager", id=game.manager, call="set_hour", hour=9.0)
        suns = [game.number(a) for a in self.isle.of("DirectionalLight")]
        for _ in range(1200):
            game.tick(1 / 60)
            now = [np.array(game.call("light", id=s)["forward"]) for s in suns]
            if last is not None:
                step = max(np.degrees(np.linalg.norm(a - b)) for a, b in zip(now, last))
                widest, turns = max(widest, step), turns + (step > 0.02)
            last = now
        self.assertGreater(turns, 5)
        self.assertLess(turns, 80)
        self.assertLess(widest, 0.17)

    def test_students_wake_up_for_the_player(self):
        """Far away they are updated a few times a second; next to the player every frame, whatever they were before."""
        game = gamehost.Game(self.isle, ("DAIslandManager", "DAStudentNPC"))
        who = max(self.isle.of("DAStudentNPC"), key=lambda a: abs(a.location.x) + abs(a.location.y))
        game.player(PLAZA)
        game.tick(1 / 60, 60)
        self.assertEqual(game.get(who, "detail"), 3)
        at = game.get(who, "location")
        game.place(game.me, (at[0] + 150, at[1], at[2] - 92))
        game.tick(1 / 60, 60)
        self.assertEqual(game.get(who, "detail"), 0)


if __name__ == "__main__":
    unittest.main()
