"""Play the cast's exported takes through the complete avatar runtime, outside the engine.

UDAAvatarComponent and UDAAvatarAnimInstance are compiled unmodified against the stand-ins in playback/engine.h, the
takes are read back from the exported FBX files (playback/takes.py), and playback/playback.cpp plays five scenes: up
stairs, a curve, a jog, a stop, a turn on the spot, a chat, a wave and a jump; down stairs, over a slope, the other
gestures, a fidget, the duel stance, treading water, the crawl and the motorcycle; the player's walk, jog and sprint
held, the changes between them, a stop from each, a right angle and reversals; a student who turns before walking off;
and stairs at a run. The last three move with the pawns' own speeds, settings and functions (playback/gameplay.py cuts
them out of the sources). It fails when a planted shoe slides, a shoe sinks into the ground, a joint jumps or a held
pace is not the pace it should be. One character per skeleton group, several frame rates, and the two protagonists, the
smallest and the tallest of the cast. The compile test needs a C++ compiler, the playback also bpy (cxx.py finds both,
or says loudly that nothing was checked).

    python -m unittest Tools.tests.test_animation_playback -v
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cxx  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MODULE = REPO / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland"
HERO, HEROINE = 0.955, 0.997          # body scales (test_python_pipeline.py pins them to the character's)
CAST = (("VroidC", "SK_Anime_StudentM1"), ("VroidA", "SK_Anime_Alexis"), ("VroidB", "SK_Anime_Mindy"))


class GaitSpeedTests(unittest.TestCase):
    def test_runtime_plays_the_gaits_at_the_speed_they_are_authored_at(self):
        # the foot lock hides a wrong reference speed from the playback: the shoes stand, the legs run at the wrong pace
        header = (MODULE / "Public" / "DAAvatarComponent.h").read_text(encoding="utf-8")
        cast = json.loads((MODULE.parents[1] / "SourceAssets" / "Data" / "cast.json").read_text(encoding="utf-8"))
        for state in ("Walk", "Run", "Sprint"):
            played = float(re.search(r"float %sAnimSpeed = ([\d.]+)f;" % state, header).group(1))
            for group, info in cast["groups"].items():
                with self.subTest(state=state, group=group):
                    self.assertAlmostEqual(info["anims"][state]["speed"], played, delta=0.01 * played)


@cxx.needs_compiler("the avatar runtime: foot sliding, joint jumps, paces")
class AnimationPlaybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = cls._tmp.name
        inc = os.path.join(cls.tmp, "inc")
        subprocess.run([sys.executable, str(HERE / "playback" / "headers.py"), str(MODULE), inc], check=True)
        subprocess.run([sys.executable, str(HERE / "playback" / "gameplay.py"), str(MODULE), os.path.join(inc, "gameplay.inl")],
                       check=True)
        cls.exe = os.path.join(cls.tmp, "playback")
        cls.build = cxx.build(HERE / "playback" / "playback.cpp", cls.exe,
                              [inc, HERE / "playback", HERE / "springs", MODULE / "Public"], ("-w",))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_runtime_compiles_whole(self):
        self.assertEqual(self.build.returncode, 0, self.build.stderr)

    @cxx.needs_bpy("foot sliding and joint jumps of the exported takes")
    def test_scene_plays_cleanly(self):
        self.assertEqual(self.build.returncode, 0, self.build.stderr)
        for group, mesh in CAST:
            takes = os.path.join(self.tmp, group + ".txt")
            read = cxx.run_bpy(HERE / "playback" / "takes.py", group, mesh, takes)
            self.assertEqual(read.returncode, 0, read.stderr)
            scales = {"VroidC": (1.0, HERO, 0.878, 1.067), "VroidA": (1.0, HEROINE)}.get(group, (1.0,))      # (Syrus, Crowler)
            runs = [(fps, scene, scale) for scale in scales for fps in (30, 60, 120) for scene in (1, 2, 3, 4, 5)]

            def play(run):
                # (no pose file: writing one takes longer than the playback)
                return run, subprocess.run([self.exe, takes, "", *map(str, run)], capture_output=True, text=True, timeout=300)
            with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
                played = list(pool.map(play, runs))
            for (fps, scene, scale), run in played:
                with self.subTest(group=group, fps=fps, scene=scene, scale=scale):
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                    self.assertIn("PLAYBACK OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
