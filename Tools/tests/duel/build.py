"""Compile the shipped duel engine, its screen and the economy outside Unreal.

The duel sources are copied unmodified into a build directory next to one-line forwarding headers for the
engine includes they use ("CoreMinimal.h", "Dom/JsonObject.h", ...), all of which resolve to
ue/UnrealShim.h. Objects are cached by content, so rebuilding after an edit only compiles what changed.

    python Tools/tests/duel/build.py [--out DIR] [--sanitize] [--opt O1]
    <DIR>/duel_runner --content DuelAcademyIsland/Content rules
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
MODULE = REPO / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland"
SOURCES = [
    "DACardRecords",
    "DADuelEngine",
    "DADuelEngineAI",
    "DADuelEngineSummons",
    "DADuelEngineCounters",
    "DADuelEngineDiagnostics",
    "DADuelResponseSelfTest",
    "DADuelSystemsSelfTest",
    "DADuelCardScriptSelfTest",
    "DADuelEngineCardSelfTest",
    "DADuelCardRulingSelfTest",
    "DADuelRulesSelfTest",
    "DADuelistAI",
    "DAEffectRuntime",
    "DAEffectRuntimeAI",
    "DAEffectRuntimeSpecials",
    "DADuelEngineDamageStep",
    "DAEffectRuntimeSelfTest",
    "DAOpponentSubsystem",
    "DAPuzzleRuntime",
    "DAPuzzleSelfTest",
    "DAOpponentTests",
    "DAProfileSubsystem",
    "DACalendarSubsystem",
    "DATitleSystem",
    "DADeckLogic",
    "DAInventorySubsystem",
    "DAShopSubsystem",
    "DAEconomyTests",
    "DADuelUI",
    "DACardArtSubsystem",
    "DACharacterPortraitSubsystem",
    "DAExamSubsystem",
    "DAExamSelfTest",
    "DAExamTests",
    "DAPuzzleTests",
]
# Module and engine headers replaced by a stand-in in ue/ instead of the empty forwarding header.
STUBBED = {path.name for path in (HERE / "ue").glob("*.h")} - {"UnrealShim.h"}
# UE's own warning set differs, so only the ones that mean a real bug are errors.
FLAGS = ["-std=c++20", "-w", "-Werror=format", "-Werror=return-type", "-Werror=uninitialized"]


def compiler(sanitize: bool = False) -> str | None:
    # Distributions often ship clang without its sanitizer runtimes; g++ always brings them.
    order = ("g++", "clang++") if sanitize else ("clang++", "g++")
    for name in (os.environ.get("CXX"), *order):
        if name and shutil.which(name):
            return name
    return None


def _write(path: Path, text: str) -> None:
    """Write only on change."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


def stage(out: Path) -> list[Path]:
    """Copy the sources and every module header they reach; returns the .cpp files to compile."""
    src = out / "src"
    forwards: set[str] = set()
    seen: set[str] = set()
    queue = [f"{name}.cpp" for name in SOURCES]
    while queue:
        name = queue.pop()
        if name in seen or name == "UnrealShim.h":
            continue
        seen.add(name)
        found = next((d / name for d in (MODULE / "Private", MODULE / "Public") if (d / name).is_file()), None)
        if name in STUBBED:
            text = (HERE / "ue" / name).read_text(encoding="utf-8")
            _write(src / name, text)
            queue += re.findall(r'^\s*#include\s+"([^"]+)"', text, re.M)
            continue
        if found is None:
            forwards.add(name)
            continue
        text = found.read_text(encoding="utf-8-sig")
        _write(src / name, text)
        queue += re.findall(r'^\s*#include\s+"([^"]+)"', text, re.M)
    for name in forwards:
        _write(src / name, '#pragma once\n#include "UnrealShim.h"\n')
    for path in list((HERE / "ue").glob("UnrealShim.*")) + [HERE / "duel_runner.cpp", HERE / "duel_ui_host.cpp", HERE / "duel_coverage.cpp", HERE / "duel_arena.cpp"]:
        _write(src / path.name, path.read_text(encoding="utf-8"))
    return sorted(src.glob("*.cpp"))


def build(out: Path, sanitize: bool = False, opt: str = "O1", jobs: int | None = None) -> Path:
    cxx = compiler(sanitize)
    if cxx is None:
        raise RuntimeError("no C++ compiler (clang++ or g++) on PATH")
    units = stage(out)
    flags = [*FLAGS, f"-{opt}", "-g1", "-I", str(out / "src")]
    if sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-fno-omit-frame-pointer"]
    headers = hashlib.sha256(" ".join([cxx, *flags]).encode())
    for header in sorted((out / "src").rglob("*.h")):
        headers.update(header.read_bytes())
    objects = out / "obj"
    objects.mkdir(parents=True, exist_ok=True)

    def compile_unit(unit: Path) -> tuple[Path, str]:
        digest = headers.copy()
        digest.update(unit.read_bytes())
        obj = objects / f"{unit.stem}-{digest.hexdigest()[:16]}.o"
        if obj.is_file():
            return obj, ""
        tmp = obj.with_suffix(".tmp")
        run = subprocess.run([cxx, *flags, "-c", str(unit), "-o", str(tmp)], capture_output=True, text=True)
        if run.returncode:
            return obj, run.stderr
        tmp.replace(obj)
        return obj, ""

    with ThreadPoolExecutor(jobs or os.cpu_count() or 2) as pool:
        results = list(pool.map(compile_unit, units))
    errors = [text for _, text in results if text]
    if errors:
        raise RuntimeError("duel engine did not compile:\n" + "\n".join(errors))
    exe = out / "duel_runner"
    link = subprocess.run([cxx, *flags, *[str(o) for o, _ in results], "-o", str(exe)], capture_output=True, text=True)
    if link.returncode:
        raise RuntimeError("duel engine did not link:\n" + link.stderr)
    return exe


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path(os.environ.get("TMPDIR", "/tmp")) / "dai-duel-build")
    parser.add_argument("--sanitize", action="store_true", help="build with AddressSanitizer and UBSan")
    parser.add_argument("--opt", default="O1")
    args = parser.parse_args()
    try:
        print(build(args.out, args.sanitize, args.opt))
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
