"""Foot planting, ground contact, gaze, speech, blinking and breath of the cast, compiled outside the engine.

Tools/tests/living/extract.py copies the DARiderIK and DABodyIK namespaces out of DAAvatarAnimInstance.cpp verbatim;
living/test_living.cpp builds them and Public/DALivingMotion.h against the UE stand-ins of springs/ue_mock.h. cxx.py
finds the compiler; without one the test is skipped and says so.

    python -m unittest Tools.tests.test_living_motion -v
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
HERE = Path(__file__).resolve().parent
MODULE = REPO / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland"
HEADER = MODULE / "Public" / "DAAvatarAnimInstance.h"
SOURCE = MODULE / "Private" / "DAAvatarAnimInstance.cpp"


@cxx.needs_compiler("foot planting, stairs, gaze and breath")
class LivingMotionTests(unittest.TestCase):
    def test_body_ik_and_state_machines(self):
        with tempfile.TemporaryDirectory() as tmp:
            inc = os.path.join(tmp, "body_extract.inc")
            subprocess.run([sys.executable, str(HERE / "living" / "extract.py"), str(HEADER), str(SOURCE), inc],
                           check=True, capture_output=True, text=True)
            exe = os.path.join(tmp, "test_living")
            build = cxx.build(HERE / "living" / "test_living.cpp", exe,
                              [tmp, HERE / "living", HERE / "springs", MODULE / "Public"], cxx.STRICT)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("LIVING OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
