"""Export named animation takes of the cast without rebuilding a single character.

    blender --background --factory-startup --python Tools/build_takes.py -- Sprint
    blender --background --factory-startup --python Tools/build_takes.py -- Run --out <dir>     try it out elsewhere

The cast stage builds every character before it exports the takes they share. A new or changed take needs none of
that: this bakes only the named ones on each group's own skeleton (dai/anime/build.py, build_takes), checks them
like the full stage does, and adds their entries to Data/cast.json. With --out the files go to that folder and
cast.json stays as it is.
"""

import argparse
import os
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOLS, ".blender_site"))
sys.path.insert(0, TOOLS)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser(prog="build_takes.py")
    ap.add_argument("states", nargs="+", help="Walk, Run, Sprint, Jump ...")
    ap.add_argument("--out", default=None, help="write the FBX files here and leave cast.json alone")
    a = ap.parse_args(argv)
    from dai.anime import build
    made = build.build_takes(a.states, out_dir=a.out, publish=a.out is None)
    for group, anims in made.items():
        for state, e in anims.items():
            print(f"  {e['name']}: {e['seconds']} s" + (f", {e['speed']} cm/s" if "speed" in e else ""))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - Blender itself would swallow it and exit 0
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
