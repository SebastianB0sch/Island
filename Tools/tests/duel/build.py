"""Compile the shipped duel engine, its screen and the economy outside Unreal.

The duel sources are copied unmodified into a temporary directory next to one-line forwarding headers for the
engine includes they use ("CoreMinimal.h", "Dom/JsonObject.h", ...), all of which resolve to
ue/UnrealShim.h. Objects are kept in the tests' cache (cxx.cache_dir) by the content of the files they were made
from, so an edit only compiles the units that include what changed, and an unchanged build is found, not made.

    python Tools/tests/duel/build.py [--out DIR] [--sanitize] [--opt O2]
    <DIR>/duel_runner --content DuelAcademyIsland/Content rules
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import cxx as cache  # noqa: E402  (the tests' cache; "cxx" is the compiler here)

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
# The rules, the AI and the screen, which play for minutes of game time, and what plays them: the units worth optimising.
HOT = {f"{name}.cpp" for name in SOURCES if name.startswith(("DADuel", "DAEffectRuntime", "DACardRecords")) and not name.endswith("SelfTest")}
HOT |= {"UnrealShim.cpp", "duel_ui_host.cpp"}
# UE's own warning set differs, so only the ones that mean a real bug are errors.
FLAGS = ["-std=c++20", "-w", "-fno-exceptions", "-Werror=format", "-Werror=return-type", "-Werror=uninitialized"]


def compiler(sanitize: bool = False) -> str | None:
    # Distributions often ship clang without its sanitizer runtimes; g++ always brings them.
    order = ("g++", "clang++") if sanitize else ("clang++", "g++")
    for name in (os.environ.get("CXX"), *order):
        if name and shutil.which(name):
            return name
    return None


def _linker() -> list[str]:
    """lld where it is installed: it links in a tenth of the time."""
    return ["-fuse-ld=lld"] if os.name != "nt" and shutil.which("ld.lld") else []


def closure() -> tuple[dict[str, str], dict[str, set[str]]]:
    """The text of every file of the build, and for each the names of all files it reaches through its includes.

    A name that is neither the module's nor a stand-in is an engine header: it forwards to the shim.
    """
    texts: dict[str, str] = {path.name: path.read_text(encoding="utf-8")
                             for path in [*(HERE / "ue").iterdir(), *HERE.glob("*.cpp")] if path.suffix in (".h", ".cpp")}
    direct: dict[str, list[str]] = {}
    queue = [f"{name}.cpp" for name in SOURCES] + [name for name in texts if name.endswith(".cpp")]
    while queue:
        name = queue.pop()
        if name in direct:
            continue
        if name not in texts:
            found = next((d / name for d in (MODULE / "Private", MODULE / "Public") if (d / name).is_file()), None)
            texts[name] = found.read_text(encoding="utf-8-sig") if found else '#pragma once\n#include "UnrealShim.h"\n'
        direct[name] = re.findall(r'^\s*#include\s+"([^"]+)"', texts[name], re.M)
        queue += direct[name]
    reach = {}
    for unit in (name for name in direct if name.endswith(".cpp")):
        reach[unit], queue = {unit}, [unit]
        while queue:
            fresh = set(direct[queue.pop()]) - reach[unit]
            reach[unit] |= fresh
            queue += fresh
    return texts, reach


def level(unit: str) -> str:
    """The optimisation of a source when the caller does not choose. The checks, the shop and the calendar run for a
    blink: translating them well would take longer than the slow version needs."""
    return "O1" if unit in HOT else "O0"


def _library(cxx: str) -> str:
    """The versions of the C and C++ libraries, which can be updated under the same compiler."""
    run = subprocess.run([cxx, "-std=c++20", "-E", "-dM", "-x", "c++", "-"], input="#include <version>\n#include <cstdlib>\n",
                         capture_output=True, text=True)
    return "".join(sorted(line for line in run.stdout.splitlines(True) if re.match(r"#define _\w*(GLIBC|LIBCPP|MSVC)\w* ", line)))


def _precompile(cxx: str, flags: list[str], opt: str, src: Path) -> list[str]:
    """Translate the shim, which every unit begins with, once per optimisation level; returns the options that use it."""
    folder = src / f"pch-{opt}"
    folder.mkdir()
    gcc = "clang" not in subprocess.run([cxx, "--version"], capture_output=True, text=True).stdout
    # clang uses the translation it is told to; g++ the one that lies next to the header it is told to include, so each
    # level needs a header of its own there. (g++ knows a copy of a header it has read, clang would read it again.)
    header = Path(shutil.copy2(src / "UnrealShim.h", folder)) if gcc else src / "UnrealShim.h"
    made = folder / ("UnrealShim.h.gch" if gcc else "UnrealShim.pch")
    more = [] if gcc else ["-fpch-instantiate-templates"]  # else every unit makes the shim's own templates again
    run = subprocess.run([cxx, *flags, *more, f"-{opt}", "-x", "c++-header", str(header), "-o", str(made)], cwd=src, capture_output=True, text=True)
    if run.returncode:
        return []                                          # the units report what is wrong with it
    return ["-include", str(header)] if gcc else [*more, "-include-pch", str(made)]


def _keep(store: Path, pattern: str, count: int) -> None:
    """Forget what was used longest ago."""
    def used(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:                                    # another run was faster
            return 0.0
    for old in sorted(store.glob(pattern), key=used, reverse=True)[count:]:
        old.unlink(missing_ok=True)


def build(out: Path, sanitize: bool = False, opt: str | None = None, jobs: int | None = None) -> Path:
    cxx = compiler(sanitize)
    if cxx is None:
        raise RuntimeError("no C++ compiler (clang++ or g++) on PATH")
    out.mkdir(parents=True, exist_ok=True)
    exe = out / "duel_runner"
    flags = list(FLAGS)
    if sanitize:
        flags += ["-g1", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-fno-omit-frame-pointer"]
    texts, reach = closure()
    hashes = {name: cache.digest(text) for name, text in texts.items()}
    levels = {unit: opt or level(unit) for unit in reach}
    store = cache.cache_dir("duel") or out / "obj"
    store.mkdir(parents=True, exist_ok=True)
    about = [cache.toolchain(cxx), _library(cxx), *flags]
    # A unit's object depends on the compiler, its libraries and the files it reaches, not on where they are compiled.
    objects = {unit: store / (Path(unit).stem + "-" + cache.digest(*about, levels[unit], *(f"{n}:{hashes[n]}" for n in sorted(names)))[:24] + ".o")
               for unit, names in reach.items()}
    # Inline functions exist once per object and the linker takes the first it meets: that has to be an optimised one.
    linked = sorted(objects, key=lambda unit: (levels[unit] == "O0", unit))
    whole = store / f"runner-{cache.digest(*about, *(objects[unit].name for unit in linked))[:24]}.exe"

    def take() -> bool:
        exe.unlink(missing_ok=True)
        try:
            os.utime(whole)
            try:
                os.link(whole, exe)
            except OSError:                                # another file system
                shutil.copy2(whole, exe)
            return True
        except FileNotFoundError:
            return False

    if take():
        return exe
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(jobs or os.cpu_count() or 2) as pool:
        src = Path(tmp)
        for name, text in texts.items():
            (src / name).parent.mkdir(parents=True, exist_ok=True)
            (src / name).write_text(text, encoding="utf-8")

        missing = []
        for unit, obj in objects.items():
            try:
                os.utime(obj)
            except FileNotFoundError:
                missing.append(unit)
        shims = {o: pool.submit(_precompile, cxx, flags, o, src) for o in sorted({levels[unit] for unit in missing})}
        wait(shims.values())

        def compile_unit(unit: str) -> str:
            errors = ""

            def write(target: str) -> None:
                nonlocal errors
                run = subprocess.run([cxx, *flags, f"-{levels[unit]}", *shims[levels[unit]].result(), "-I", ".", "-c", unit, "-o", target],
                                     cwd=src, capture_output=True, text=True)
                errors = run.stderr or "failed" if run.returncode else ""
                if errors:
                    raise ChildProcessError
            try:
                cache.publish(objects[unit], write)
            except ChildProcessError:
                pass
            return errors

        # The longest first, so that no core waits for one that was started last.
        missing.sort(key=lambda unit: len(texts[unit]) * (1 if levels[unit] == "O0" else 5), reverse=True)
        errors = [text for text in pool.map(compile_unit, missing) if text]
        if errors:
            raise RuntimeError("duel engine did not compile:\n" + "\n".join(errors))

        def link(target: str) -> None:
            run = subprocess.run([cxx, *flags, *_linker(), *(str(objects[unit]) for unit in linked), "-o", target], capture_output=True, text=True)
            if run.returncode:
                raise RuntimeError("duel engine did not link:\n" + run.stderr)
            os.chmod(target, 0o755)
        cache.publish(whole, link)
    _keep(store, "*.o", 400)
    _keep(store, "runner-*.exe", 8)
    if not take():
        raise RuntimeError("the duel runner vanished from " + str(store))
    return exe


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path(os.environ.get("TMPDIR", "/tmp")) / "dai-duel-build")
    parser.add_argument("--sanitize", action="store_true", help="build with AddressSanitizer and UBSan")
    parser.add_argument("--opt", help="one optimisation level for everything")
    args = parser.parse_args()
    try:
        print(build(args.out, args.sanitize, args.opt))
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
