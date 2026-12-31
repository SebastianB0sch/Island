"""How long a frame of the uncooked game takes on this machine: a table of the views of a tour, for each graphics level.

    python Tools/tour/bench.py --size 3840x2160                      all four levels at 4K
    python Tools/tour/bench.py --size 2560x1440 --levels Balanced --save new.json
    python Tools/tour/bench.py --size 2560x1440 --levels Balanced --save new.json --against old.json

Build the level first (Build Island). To compare with an older version: check it out, build it, run with --save old.json, come
back, build again and run with --against old.json. A version from before the graphics levels runs all of them at the engine's
Epic and full resolution, so compare it with Native. Leave the window in front and other programs closed.

If Performance is hardly faster than Native, the processor is what the game waits for, else the graphics card.
"""

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import run_tour

HERE = Path(__file__).resolve().parent
LEVELS = ("Performance", "Balanced", "High", "Native")
LINE = re.compile(r"DATour: (\S+) frame ([\d.]+) ms \(median\), ([\d.]+) ms \(95th percentile\)")
SETTLE = 300                                                    # frames per view; the second half is measured


def times(lines):
    """{view: [median, 95th percentile] in ms} from the lines of a tour's log."""
    return {m.group(1): [float(m.group(2)), float(m.group(3))] for m in map(LINE.search, lines) if m}


def table(runs, old=None):
    """The report as text. runs: {level: {view: [median, p95]}}; old: the same of another version."""
    names = list(dict.fromkeys(v for run in runs.values() for v in run))
    out = ["median ms, (95th percentile)" + ", change against the older version" * bool(old), "",
           f"{'view':16}" + "".join(f"{level:>24}" for level in runs)]

    def cell(level, new, was):
        text = f"{new[0]:.1f} ({new[1]:.1f})" if new else "-"
        if new and was:
            text += f" {100 * (new[0] / was[0] - 1):+.0f}%"
        return f"{text:>24}"
    for name in names:
        out.append(f"{name:16}" + "".join(cell(k, run.get(name), (old or {}).get(k, {}).get(name)) for k, run in runs.items()))
    out.append(f"{'frames a second':16}" + "".join(f"{1000 * len(run) / sum(t[0] for t in run.values()):>24.0f}" if run else f"{'-':>24}" for run in runs.values()))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--shots", default=str(HERE / "perf.json"))
    ap.add_argument("--size", default="2560x1440")
    ap.add_argument("--levels", default=",".join(LEVELS))
    ap.add_argument("--save", default="", help="keep the numbers in this file")
    ap.add_argument("--against", default="", help="file of an earlier --save to compare with")
    ap.add_argument("--timeout", type=int, default=1500)
    a = ap.parse_args()
    levels = a.levels.split(",")
    if not set(levels) <= set(LEVELS):
        ap.error(f"levels are {', '.join(LEVELS)}")
    old = json.loads(Path(a.against).read_text(encoding="utf-8")) if a.against else {}
    if old and old["size"] != a.size:
        ap.error(f"{a.against} was measured at {old['size']}")
    tour = json.loads(Path(a.shots).read_text(encoding="utf-8"))
    for shot in tour["shots"]:
        shot["settle"] = SETTLE
    runs = {}
    for level in levels:
        print(f"{level} ...", flush=True)
        with tempfile.TemporaryDirectory(prefix="dabench_") as out:
            code, lines = run_tour.fly(tour, out, a.size, 60, "r.VSync 0,t.MaxFPS 0", [f"-DAGraphics={level}"], a.timeout)
        runs[level] = times(lines)
        if code or len(runs[level]) < len(tour["shots"]):
            print("\n".join(lines))
            print(f"the game ended with {code} after {len(runs[level])} of {len(tour['shots'])} views")
            return 1
    print(f"\n{a.size}, {table(runs, old.get('runs'))}")
    if a.save:
        Path(a.save).write_text(json.dumps({"size": a.size, "runs": runs}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
