"""Import the editor scripts (DuelAcademyIsland/Content/Python/duel_academy) against a stand-in for `unreal`."""

import contextlib
import importlib
import sys
from pathlib import Path

PYTHON = Path(__file__).resolve().parents[2] / "DuelAcademyIsland" / "Content" / "Python"


@contextlib.contextmanager
def scripts(fake):
    """duel_academy.build, freshly imported with `fake` as its unreal; every module is put back afterwards, because other
    tests of the same process import the scripts with stand-ins of their own."""
    def ours(name):
        return name == "unreal" or name.split(".")[0] == "duel_academy"
    kept = {name: sys.modules.pop(name) for name in list(sys.modules) if ours(name)}
    sys.modules["unreal"] = fake
    sys.path.insert(0, str(PYTHON))
    try:
        yield importlib.import_module("duel_academy.build")
    finally:
        sys.path.remove(str(PYTHON))
        for name in [n for n in sys.modules if ours(n)]:
            del sys.modules[name]
        sys.modules.update(kept)
