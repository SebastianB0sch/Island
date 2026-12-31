"""Fly the camera tour (UDATourSubsystem) in the uncooked game and collect the pictures.

    python Tools/tour/run_tour.py Tools/tour/areas.json --out <folder> [--only sea_open,plaza] [--size 1600x900]
    python Tools/tour/run_tour.py Tools/tour/gaits.json --out <folder>
    ... faces.json (blinking and lip-sync, close and from a distance), player_view.json (the player's own camera at the
    water), perf.json (frame times, see also bench.py), water.json

Fixed 30 Hz steps, so a busy machine makes it slower but not different. Live Coding is switched off for the
run: its lock belongs to UnrealEditor.exe and would block builds of every other project on the machine.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROJECT = os.path.join(REPO, "DuelAcademyIsland", "DuelAcademyIsland.uproject")
ENGINE = os.environ.get("UE_ROOT", r"C:\Program Files\Epic Games\UE_5.8")


def fly(tour, out, size="1600x900", fps=30, commands="", extra=(), timeout=1500):
    """Runs the game through the shots of a tour. Returns (exit code, the lines of its log that matter)."""
    out = os.path.abspath(out)
    os.makedirs(out, exist_ok=True)
    fd, path = tempfile.mkstemp(suffix=".json", prefix="datour_")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(tour, fh)
    w, h = size.lower().split("x")
    log = os.path.join(out, "tour.log")
    if os.path.exists(log):
        os.unlink(log)
    cmd = [os.path.join(ENGINE, "Engine", "Binaries", "Win64", "UnrealEditor.exe"), PROJECT, "-game",
           f"-DATour={path}", f"-DATourOut={out}", "-windowed", f"-ResX={w}", f"-ResY={h}",
           "-benchmark", f"-fps={fps}", "-unattended", "-nosplash", "-nosound", f"-abslog={log}",
           "-ini:EditorPerProjectUserSettings:[/Script/LiveCoding.LiveCodingSettings]:bEnabled=False"]
    if commands:
        cmd.append(f"-ExecCmds={commands}")
    try:
        code = subprocess.run(cmd + list(extra), timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        code = -1
        print("timed out")
    finally:
        os.unlink(path)
    lines = []
    if os.path.exists(log):
        with open(log, encoding="utf-8", errors="replace") as fh:
            lines = [line.rstrip() for line in fh
                     if "DATour:" in line or "Graphics:" in line or "Fatal error" in line or "Error: Failed to compile Material" in line]
    return code, lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("shots")
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="", help="comma separated shot names (prefixes)")
    ap.add_argument("--size", default="1600x900")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--timeout", type=int, default=1500)
    ap.add_argument("--exec", default="", help="console commands, comma separated")
    ap.add_argument("extra", nargs="*", help="more engine arguments (after --)")
    a = ap.parse_args()

    with open(a.shots, encoding="utf-8") as fh:
        tour = json.load(fh)
    if a.only:
        want = tuple(a.only.split(","))
        tour["shots"] = [s for s in tour["shots"] if s["name"].startswith(want)]
    if not tour["shots"]:
        sys.exit("no shots selected")
    out = os.path.abspath(a.out)
    code, lines = fly(tour, out, a.size, a.fps, a.exec, a.extra, a.timeout)
    print("\n".join(lines))
    print(f"exit {code}, {len([f for f in os.listdir(out) if f.endswith('.png')])} pictures in {out}")
    return 0 if code == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
