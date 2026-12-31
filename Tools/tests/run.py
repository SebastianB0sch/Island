"""Run every automatic check of the repository that needs no Unreal, in parallel.

    python Tools/tests/run.py                       # everything
    python Tools/tests/run.py water dressing        # only what has one of these words in its name
    python Tools/tests/run.py --list                # what there is and how long it took last time
    python Tools/tests/run.py -j 1 -v               # one after the other, with every test's name

Two kinds of check: the unittest classes of Tools/tests/test_*.py, one class per job so that a slow file spreads over the
processor's cores, and the validators in CHECKS below, which are scripts with an exit status. The longest go first (their
times are remembered in Tools/.cache/tests). `python -m unittest discover -s Tools/tests` runs the same unittest classes
one after the other.

Exit status 1 when a check fails, when a class was not found by the loader, or, with --strict, when anything was skipped.
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import io
import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _threads in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):    # the cores belong to the jobs
    os.environ.setdefault(_threads, "1")
sys.path.insert(0, str(HERE))
import cxx  # noqa: E402

# Name -> command (after the interpreter), from the repository root. {tmp} is a new directory of the job.
CHECKS = {
    "validate:data-contracts": ["Tools/validate/validate_all.py"],
    "validate:canon": ["Tools/canon/validate_canon.py", "--no-report"],
    "validate:puzzles": ["Tools/puzzles/validate.py"],
    "validate:decks": ["Tools/economy/validate_decks.py"],
    "validate:packs": ["Tools/economy/validate_packs.py"],
    "validate:world-layout": ["Tools/world/validate_layout.py"],
    "validate:interiors": ["Tools/world/test_interiors.py"],
    "validate:reachability": ["Tools/world/check_reachability.py"],
    "validate:opponent-decks": ["Tools/opponents/import_canon_decks.py", "--check"],
    "validate:effects": ["Tools/effects/validate_effects.py"],
    "validate:effect-pipeline": ["Tools/effects/test_effects.py"],
    "validate:effect-coverage": ["Tools/effects/coverage.py", "--check"],
    "validate:effect-report": ["Tools/effects/report_coverage.py", "--check"],
    "validate:portraits": ["Tools/portrait_check.py", "--strict"],
    "validate:smoke-harness": ["Tools/integration/run_smoke.py", "--validate", "--report-dir", "{tmp}",
                               "--validate-report", "{tmp}/validate.json", "--report", "{tmp}/smoke.json"],
    "validate:smoke-dry-run": ["Tools/integration/run_smoke.py", "--all", "--dry-run", "--report-dir", "{tmp}",
                               "--report", "{tmp}/smoke.json"],
}


def classes(path):
    """The names of a test file's top-level classes that have, or may inherit, test methods. Read, not imported: an
    import of bpy here would cost more than most of the tests."""
    found = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.ClassDef) and node.bases and any(
                "TestCase" in ast.unparse(b) or ast.unparse(b) in found for b in node.bases):
            found.append(node.name)
    return found


def discover():
    jobs = [f"{path.stem}.{name}" for path in sorted(HERE.glob("test_*.py")) for name in classes(path)]
    return jobs + list(CHECKS)


class _Result(unittest.TextTestResult):
    """Remembers how long every test took."""

    def startTest(self, test):
        self._began = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        self.times.append((time.perf_counter() - self._began, test.id()))
        super().stopTest(test)


def run_job(name):
    """Run one job in this process; everything it or its children print goes into the report."""
    began = time.perf_counter()
    report = {"name": name, "ran": 0, "skipped": [], "times": [], "module_total": None}
    with tempfile.TemporaryFile() as sink:
        sys.stdout.flush(), sys.stderr.flush()
        kept = os.dup(1), os.dup(2)
        os.dup2(sink.fileno(), 1), os.dup2(sink.fileno(), 2)
        try:
            if name in CHECKS:
                with tempfile.TemporaryDirectory() as tmp:
                    done = subprocess.run([sys.executable, *[a.replace("{tmp}", tmp) for a in CHECKS[name]]], cwd=REPO,
                                          stdin=subprocess.DEVNULL)
                report["ok"], report["ran"] = done.returncode == 0, 1
            else:
                os.chdir(REPO)
                loader = unittest.TestLoader()
                suite = loader.loadTestsFromName(name)
                text = io.StringIO()
                result = unittest.TextTestRunner(stream=text, resultclass=type("Result", (_Result,), {"times": []}),
                                                 verbosity=0).run(suite)
                report.update(ok=result.wasSuccessful() and not loader.errors, ran=result.testsRun, times=result.times,
                              skipped=[(t.id(), why) for t, why in result.skipped],
                              module_total=unittest.TestLoader().loadTestsFromName(name.split(".")[0]).countTestCases())
                if not report["ok"]:
                    os.write(1, ("\n".join([text.getvalue(), *loader.errors])).encode("utf-8", "replace"))
        except BaseException as error:  # noqa: BLE001 - a job must never take the pool down
            report["ok"] = False
            os.write(1, f"{type(error).__name__}: {error}\n".encode("utf-8", "replace"))
        finally:
            sys.stdout.flush(), sys.stderr.flush()
            os.dup2(kept[0], 1), os.dup2(kept[1], 2)
            os.close(kept[0]), os.close(kept[1])
        sink.seek(0)
        report["output"] = sink.read().decode("utf-8", "replace")
    report["seconds"] = time.perf_counter() - began
    return report


def _times_file():
    store = cxx.cache_dir("times")
    return store / "seconds.json" if store else None


def _read_times():
    try:
        return json.loads(_times_file().read_text(encoding="utf-8"))
    except (AttributeError, OSError, ValueError):
        return {}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("words", nargs="*", help="run only the checks with one of these in their name")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 2)
    ap.add_argument("-v", "--verbose", action="store_true", help="print every check, not only what went wrong")
    ap.add_argument("--list", action="store_true", help="list the checks with their last times and stop")
    ap.add_argument("--strict", action="store_true", help="a skipped test is a failure")
    ap.add_argument("--slowest", type=int, default=5, metavar="N", help="list the N slowest tests at the end (default 5)")
    a = ap.parse_args(argv)
    known = _read_times()
    jobs = [j for j in discover() if not a.words or any(w.lower() in j.lower() for w in a.words)]
    jobs.sort(key=lambda j: -known.get(j, 1e9))                 # what was never timed may be long
    if a.list:
        for job in jobs:
            print(f"{known[job]:8.2f} s  {job}" if job in known else f"       ? s  {job}")
        return 0
    if not jobs:
        print("no check has", " or ".join(a.words), "in its name")
        return 1

    began = time.perf_counter()
    reports = []
    # a new process for each would import bpy a dozen times; spawn, because Blender's threads do not survive a fork
    with concurrent.futures.ProcessPoolExecutor(max(1, min(a.jobs, len(jobs))), multiprocessing.get_context("spawn")) as pool:
        for future in concurrent.futures.as_completed({pool.submit(run_job, j): j for j in jobs}):
            r = future.result()
            reports.append(r)
            if not r["ok"]:
                print(f"\nFAIL {r['name']} ({r['seconds']:.1f} s)\n{r['output'].rstrip()}\n", flush=True)
            elif a.verbose:
                print(f"ok   {r['name']} ({r['ran']} tests, {r['seconds']:.2f} s)", flush=True)
                for seconds, test in r["times"]:
                    print(f"       {seconds:7.3f} s  {test}")
    failed = [r["name"] for r in reports if not r["ok"]]

    # A class the reading above does not recognise would silently never run.
    if not a.words:
        for module in {r["name"].split(".")[0] for r in reports if r["module_total"] is not None}:
            mine = [r for r in reports if r["name"].split(".")[0] == module and r["module_total"] is not None]
            total = max(r["module_total"] for r in mine)
            if sum(r["ran"] for r in mine) != total and all(r["ok"] for r in mine):
                print(f"\nFAIL {module}: {total} tests in the file, {sum(r['ran'] for r in mine)} ran")
                failed.append(module)

    for line in sorted({ln for r in reports for ln in r["output"].splitlines() if ln.startswith("*** NOT CHECKED")}):
        print(line)
    skipped = [s for r in reports for s in r["skipped"]]
    for why in sorted({why for _, why in skipped}):
        print(f"skipped {sum(1 for _, w in skipped if w == why):3d}: {why}")
    if a.slowest:
        tests = [t for r in reports for t in r["times"]] + [(r["seconds"], r["name"]) for r in reports if r["name"] in CHECKS]
        for seconds, test in sorted(tests, reverse=True)[:a.slowest]:
            print(f"{seconds:7.2f} s  {test}")
    if path := _times_file():
        known.update({r["name"]: round(r["seconds"], 3) for r in reports})
        cxx.publish(path, lambda tmp: Path(tmp).write_text(json.dumps(known, indent=0, sort_keys=True), encoding="utf-8"))
    print(f"{'FAILED: ' + ', '.join(sorted(failed)) if failed else 'OK'}: {sum(r['ran'] for r in reports)} tests in "
          f"{len(reports)} jobs, {len(skipped)} skipped, {time.perf_counter() - began:.1f} s")
    return 1 if failed or (a.strict and skipped) else 0


if __name__ == "__main__":
    raise SystemExit(main())
