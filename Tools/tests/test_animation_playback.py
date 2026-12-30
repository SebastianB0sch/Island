"""Play the cast's exported takes through the complete avatar runtime, outside the engine.

UDAAvatarComponent and UDAAvatarAnimInstance are compiled unmodified against the stand-ins in playback/engine.h, the
takes are read back from the exported FBX files (playback/takes.py, held against Blender's importer where there is a
Blender), and playback/playback.cpp plays five scenes: up
stairs, a curve, a jog, a stop, a turn on the spot, a chat, a wave and a jump; down stairs, over a slope, the other
gestures, a fidget, the duel stance, treading water, the crawl and the motorcycle; the player's walk, jog and sprint
held, the changes between them, a stop from each, a right angle and reversals; a student who turns before walking off;
and stairs at a run. The last three move with the pawns' own speeds, settings and functions (playback/gameplay.py cuts
them out of the sources). It fails when a planted shoe slides, a shoe sinks into the ground, a joint jumps or a held
pace is not the pace it should be. One character per skeleton group, several frame rates, and the two protagonists, the
smallest and the tallest of the cast. It all needs a C++ compiler, the playback also numpy (without either it says loudly
that nothing was checked).

What takes.py read is kept in Tools/.cache/tests until one of the files or the reader changes; the scenes are played anew
every time.

    python -m unittest Tools.tests.test_animation_playback -v
"""

import importlib.util
import json
import os
import re
import runpy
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
ANIME = REPO / "DuelAcademyIsland" / "SourceAssets" / "Meshes" / "Characters" / "Anime"
READER = HERE / "playback" / "takes.py"
HAS_NUMPY = importlib.util.find_spec("numpy") is not None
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
        runpy.run_path(str(HERE / "playback" / "headers.py"))["main"](MODULE, inc)
        runpy.run_path(str(HERE / "playback" / "gameplay.py"))["main"](MODULE, os.path.join(inc, "gameplay.inl"))
        cls.exe = os.path.join(cls.tmp, "playback")
        cls.build = cxx.build(HERE / "playback" / "playback.cpp", cls.exe,
                              [inc, HERE / "playback", HERE / "springs", MODULE / "Public"], ("-w",), opt="O2")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_runtime_compiles_whole(self):
        self.assertEqual(self.build.returncode, 0, self.build.stderr)

    def takes(self, group, mesh):
        """The file takes.py makes of one skeleton group."""
        store = cxx.cache_dir("takes")
        path = Path(self.tmp) / (group + ".bin")
        if store:
            files = [ANIME / (mesh + ".fbx"), *sorted(ANIME.glob("A_Anime_%s_*.fbx" % group))]
            path = store / ("%s-%s.bin" % (group, cxx.digest(READER, *(f.name for f in files), *files)[:24]))
            if path.exists():
                return path

        def write(to):
            # (a Python of its own for each group: they are read side by side; a Blender brings its own numpy)
            read = (subprocess.run([sys.executable, str(READER), group, mesh, to], capture_output=True, text=True, errors="replace")
                    if HAS_NUMPY else cxx.run_bpy(READER, group, mesh, to))
            self.assertEqual(read.returncode, 0, read.stdout + read.stderr)
        cxx.publish(path, write)
        if store:
            # (another run, of another checkout, may be playing one of the others)
            for old in sorted(store.glob(group + "-*.bin"), key=os.path.getmtime, reverse=True)[3:]:
                try:
                    old.unlink()
                except OSError:                            # in use, or already gone
                    pass
        return path

    @(lambda test: test) if HAS_NUMPY else cxx.needs_bpy("foot sliding and joint jumps of the exported takes")
    def test_scene_plays_cleanly(self):
        self.assertEqual(self.build.returncode, 0, self.build.stderr)
        with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
            takes = dict(zip([group for group, _ in CAST], pool.map(lambda who: self.takes(*who), CAST)))
            scales = {"VroidC": (1.0, HERO, 0.878, 1.067), "VroidA": (1.0, HEROINE), "VroidB": (1.0,)}      # (Syrus, Crowler)
            # the longest first, so that no core is left with one at the end
            runs = [(group, fps, scene, scale) for fps in (120, 60, 30) for scene in (2, 3, 1, 4, 5) for group, _ in CAST
                    for scale in scales[group]]

            def play(run):
                # (no pose file: writing one takes longer than the playback)
                return run, subprocess.run([self.exe, str(takes[run[0]]), "", *map(str, run[1:])], capture_output=True, text=True,
                                           timeout=300)
            played = list(pool.map(play, runs))
        for (group, fps, scene, scale), run in played:
            with self.subTest(group=group, fps=fps, scene=scene, scale=scale):
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertIn("PLAYBACK OK", run.stdout)


@unittest.skipUnless(HAS_NUMPY, "needs numpy")
class TakeReaderTests(unittest.TestCase):
    @cxx.needs_bpy("the reader of the takes against Blender's own")
    def test_poses_are_those_blenders_importer_gives(self):
        """Two short takes, one at each frame rate, on the lightest file with the whole skeleton: a second instead of the
        minute that all of them take."""
        import numpy as np
        group, mesh, states = "VroidB", "SK_Anime_VroidB_DuelDisk", ("Jump", "Sprint")
        with tempfile.TemporaryDirectory() as tmp:
            ours, theirs = Path(tmp, "ours.bin"), Path(tmp, "theirs.bin")
            runpy.run_path(str(READER))["main"](group, mesh, ours, states)
            run = cxx.run_bpy(HERE / "playback" / "blender.py", group, mesh, theirs, *states)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            (head, own), (other, blender) = (path.read_bytes().split(b"\n\n", 1) for path in (ours, theirs))
        self.assertEqual(head, other)
        own, blender = (np.frombuffer(data, "<f4").reshape(-1, 7).astype(float) for data in (own, blender))
        self.assertEqual(own.shape, blender.shape)
        sign = np.where((own[:, :4] * blender[:, :4]).sum(1) < 0, -1, 1)[:, None]          # (q and -q are one rotation)
        # Blender poses in single precision: twice what it is off by over all the takes of the three groups
        self.assertLess(np.abs(own[:, :4] * sign - blender[:, :4]).max(), 4e-5)
        self.assertLess(np.abs(own[:, 4:] - blender[:, 4:]).max(), 4e-4)


if __name__ == "__main__":
    unittest.main()
