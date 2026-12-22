"""Play the cast's exported takes through the complete avatar runtime, outside the engine.

UDAAvatarComponent and UDAAvatarAnimInstance are compiled unmodified against the stand-ins in playback/engine.h, the
takes are read back from the exported FBX files (playback/takes.py), and playback/playback.cpp sends the character up
stairs, through a curve and a sprint, to a stop, round on the spot, into a chat, a wave and a jump. It fails when a
planted shoe slides, a shoe sinks into the ground or a joint jumps. One character per skeleton group and several frame
rates. The compile test needs a C++ compiler, the playback also bpy.

    python -m unittest Tools.tests.test_animation_playback -v
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MODULE = REPO / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland"
CAST = (("VroidC", "SK_Anime_StudentM1"), ("VroidA", "SK_Anime_Alexis"), ("VroidB", "SK_Anime_Mindy"))


def _compiler():
    for c in ("clang++", "g++"):
        if shutil.which(c):
            return c
    return None


@unittest.skipIf(_compiler() is None, "no C++ compiler")
class AnimationPlaybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = cls._tmp.name
        inc = os.path.join(cls.tmp, "inc")
        subprocess.run([sys.executable, str(HERE / "playback" / "headers.py"), str(MODULE), inc], check=True)
        cls.exe = os.path.join(cls.tmp, "playback")
        cls.build = subprocess.run(
            [_compiler(), "-std=c++20", "-O1", "-w", "-I", inc, "-I", str(HERE / "playback"), "-I", str(HERE / "springs"),
             "-I", str(MODULE / "Public"), str(HERE / "playback" / "playback.cpp"), "-o", cls.exe],
            capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_runtime_compiles_whole(self):
        self.assertEqual(self.build.returncode, 0, self.build.stderr)

    @unittest.skipIf(importlib.util.find_spec("bpy") is None, "needs bpy")
    def test_scene_plays_cleanly(self):
        self.assertEqual(self.build.returncode, 0, self.build.stderr)
        for group, mesh in CAST:
            takes = os.path.join(self.tmp, group + ".txt")
            read = subprocess.run([sys.executable, str(HERE / "playback" / "takes.py"), group, mesh, takes],
                                  capture_output=True, text=True)
            self.assertEqual(read.returncode, 0, read.stderr)
            for fps in (30, 60, 120):
                with self.subTest(group=group, fps=fps):
                    run = subprocess.run([self.exe, takes, os.devnull, str(fps)], capture_output=True, text=True, timeout=300)
                    self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                    self.assertIn("PLAYBACK OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
