"""Foot planting, ground contact, gaze, speech, blinking and breath of the cast, compiled outside the engine.

Tools/tests/living/extract.py copies the DARiderIK and DABodyIK namespaces out of DAAvatarAnimInstance.cpp verbatim;
living/test_living.cpp builds them and Public/DALivingMotion.h against the UE stand-ins of springs/ue_mock.h. Skipped
when no C++ compiler is installed.

    python -m unittest Tools.tests.test_living_motion -v
"""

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
HEADER = MODULE / "Public" / "DAAvatarAnimInstance.h"
SOURCE = MODULE / "Private" / "DAAvatarAnimInstance.cpp"


def _compiler():
    for c in ("clang++", "g++"):
        if shutil.which(c):
            return c
    return None


@unittest.skipIf(_compiler() is None, "no C++ compiler")
class LivingMotionTests(unittest.TestCase):
    def test_body_ik_and_state_machines(self):
        with tempfile.TemporaryDirectory() as tmp:
            inc = os.path.join(tmp, "body_extract.inc")
            subprocess.run([sys.executable, str(HERE / "living" / "extract.py"), str(HEADER), str(SOURCE), inc],
                           check=True, capture_output=True, text=True)
            exe = os.path.join(tmp, "test_living")
            build = subprocess.run([_compiler(), "-std=c++20", "-O1", "-Wall", "-Werror", "-Wno-unused-function",
                                    "-Wno-unused-variable", "-Wno-unused-const-variable", "-Wno-unknown-warning-option",
                                    "-Wno-subobject-linkage", "-I", tmp, "-I", str(HERE / "living"),
                                    "-I", str(HERE / "springs"), "-I", str(MODULE / "Public"),
                                    str(HERE / "living" / "test_living.cpp"), "-o", exe], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("LIVING OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
