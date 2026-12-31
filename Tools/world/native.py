"""navgrid.cpp as a ctypes library: load() -> the library, or None where there is no compiler (navgrid.py then does the
same in numpy, some fifty times slower).

The library is built once and kept in the test cache (Tools/tests/cxx.py) under the hash of its source, the compiler
and the flags.  DAI_NATIVE=off leaves it out.
"""

from __future__ import annotations

import ctypes
import functools
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "navgrid.cpp"
# no fused multiply-add: the numpy version has none either, and the two are held to the same bits (cl fuses nothing by itself)
FLAGS = ("-ffp-contract=off", "-fvisibility=hidden")

P, I, D, N = ctypes.c_void_p, ctypes.c_int64, ctypes.c_double, ctypes.c_int32
_SIGNATURES = {
    "field_build": (P, P, P, I, P, I, I, D, D, D, D, D, N, D), "field_free": (None, P), "field_floors": (I, P),
    "field_solids": (I, P), "field_smooth": (D, P),
    "field_export": (None, P, P, P, P, P, P, P, P), "field_roofed": (None, P, D, N, P),
    "field_take": (None, P, P, I, P, P, P), "field_neighbours": (None, P, D, N, P), "field_edge": (None, P, P),
    "field_stand": (None, P, D, P, P), "field_snap": (I, P, D, D, D, D, D, P),
    "field_window": (I, P, D, D, D, D, D, P, I), "field_flood": (None, P, P, I, P, P, P, I),
    "field_largest": (I, P, P), "field_sheets": (I, P, P, P, P, P), "field_sheets_free": (None, P, P),
    "relaxed_flood": (P, P, P, P, P, D), "relaxed_free": (None, P), "relaxed_count": (I, P),
    "relaxed_sheets": (None, P, P, P, P), "relaxed_route": (I, P, I, P, I),
    "soup_new": (P, P, P), "soup_free": (None, P), "soup_size": (I, P), "soup_tris": (P, P), "soup_cls": (P, P),
    "soup_ids": (P, P), "soup_mesh": (I, P, P, I, D, D, P, N, N), "soup_props": (I, P, P, I, P, I, N, N),
    "soup_select": (I, P, P, P, P, I), "mesh_bounds": (None, P, I, D, D, P, P, P),
    "ray_hit": (D, P, P, P, I, D), "field_buried": (None, P, P, P, P, I, D, P, I, P, P),
}


@functools.lru_cache(maxsize=None)
def load():
    if os.environ.get("DAI_NATIVE") == "off":
        return None
    tests = str(HERE.parent / "tests")
    sys.path.append(tests)
    try:
        import cxx
    except ImportError:
        return None
    finally:
        sys.path.remove(tests)
    if cxx.compiler() is None:
        return None
    try:
        return _bind(cxx.build_library(SOURCE, opt="O2", flags=FLAGS))
    except RuntimeError as e:
        print(f"navgrid.cpp does not build, using numpy instead:\n{e}", file=sys.stderr)
        return None


def _bind(path):
    lib = ctypes.CDLL(str(path))
    for name, (result, *args) in _SIGNATURES.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = result, args
    return lib
