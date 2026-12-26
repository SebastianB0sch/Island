"""The Unreal hair spring solver, compiled outside the engine.

Tools/tests/springs/extract.py copies the spring solver out of DAAvatarAnimInstance.cpp verbatim (the
spring parameter namespace, FDASpringChain, BuildChains, ApplySprings); test_springs.cpp builds it against
small stand-ins for the UE types (springs/ue_mock.h) and runs it on a synthetic head of hair. cxx.py
finds the compiler; without one the test is skipped and says so.

    python -m unittest Tools.tests.test_hair_springs -v
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cxx  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent / "springs"
SOURCE = REPO / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland" / "Private" / "DAAvatarAnimInstance.cpp"


@cxx.needs_compiler("the hair spring solver")
class HairSpringSolverTests(unittest.TestCase):
    def test_solver_compiles_and_behaves(self):
        with tempfile.TemporaryDirectory() as tmp:
            inc = os.path.join(tmp, "solver_extract.inc")
            subprocess.run([sys.executable, str(HERE / "extract.py"), str(SOURCE), inc], check=True,
                           capture_output=True, text=True)
            exe = os.path.join(tmp, "test_springs")
            build = cxx.build(HERE / "test_springs.cpp", exe, [tmp, HERE], cxx.STRICT)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("SPRINGS OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
