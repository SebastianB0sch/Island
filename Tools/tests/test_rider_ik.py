"""The Unreal motorcycle rider IK, compiled outside the engine.

Tools/tests/rider/extract.py copies FDARiderIKTargets and the DARiderIK namespace out of DAAvatarAnimInstance.h/.cpp
verbatim; rider/test_rider.cpp builds them against the UE stand-ins of springs/ue_mock.h and poses the cast
skeleton (with arbitrary bone axes) seated, tucked, standing on the pegs, with a foot down, as a smaller rider and
half-way through getting on. cxx.py finds the compiler; without one the tests are skipped and say so.

    python -m unittest Tools.tests.test_rider_ik -v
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


@cxx.needs_compiler("the motorcycle rider")
class RiderIKTests(unittest.TestCase):
    def test_solver_compiles_and_poses_the_rider(self):
        with tempfile.TemporaryDirectory() as tmp:
            inc = os.path.join(tmp, "rider_extract.inc")
            subprocess.run([sys.executable, str(HERE / "rider" / "extract.py"), str(HEADER), str(SOURCE), inc],
                           check=True, capture_output=True, text=True)
            exe = os.path.join(tmp, "test_rider")
            build = cxx.build(HERE / "rider" / "test_rider.cpp", exe, [tmp, HERE / "springs"], cxx.STRICT)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("RIDER OK", run.stdout)

    def test_posture_through_a_ride(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(HERE / "rider" / "style.py"), str(MODULE / "Public" / "DAMotorcycleComponent.h"),
                            str(MODULE / "Private" / "DAMotorcycleComponent.cpp"), os.path.join(tmp, "style_extract.inc")],
                           check=True, capture_output=True, text=True)
            Path(tmp, "CoreMinimal.h").write_text('#pragma once\n#include "ue_mock.h"\n', encoding="utf-8")
            exe = os.path.join(tmp, "test_style")
            build = cxx.build(HERE / "rider" / "test_style.cpp", exe, [tmp, HERE / "springs", MODULE / "Public"],
                              ("-Wall", "-Wextra", "-Wshadow", "-Werror=shadow"))
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("STYLE OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
