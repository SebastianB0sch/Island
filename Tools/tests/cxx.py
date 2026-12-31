"""Find a C++ compiler for the tests that build parts of the module outside the engine, and a Python with bpy.

clang++ and g++ are taken from PATH. On Windows neither usually is, but the module itself cannot be built without
Visual Studio, so its cl.exe is there: vswhere names the installation and vcvars64.bat the environment. Some tests
need Blender's bpy: this Python if it has the module, else an installed Blender in the background.

A build is kept in Tools/.cache/tests (DAI_TEST_CACHE moves it, DAI_TEST_CACHE=off disables it) and reused while the
compiler, the flags, the source and every header it read have the same content: an unchanged test costs its run, not
its compile.

A test that cannot run says so on stderr as well as in the skip (announce): a skipped check reads like a pass in the
summary line.
"""

import contextlib
import functools
import glob
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

NO_COMPILER = "no C++ compiler: neither clang++ / g++ on PATH nor Visual Studio's C++ tools were found"
NO_BPY = "no bpy: neither this Python has the module nor was a Blender installation found (set BLENDER)"


@functools.lru_cache(maxsize=None)
def _msvc():
    """The environment cl.exe needs, or None."""
    base = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere = os.path.join(base, "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if os.name != "nt" or not os.path.exists(vswhere):
        return None
    found = subprocess.run([vswhere, "-latest", "-products", "*", "-format", "json", "-requires",
                            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"], capture_output=True, text=True)
    try:
        roots = [i["installationPath"] for i in json.loads(found.stdout)]
    except (ValueError, KeyError):
        return None
    for root in roots:
        bat = os.path.join(root, "VC", "Auxiliary", "Build", "vcvars64.bat")
        if not os.path.exists(bat):
            continue
        out = subprocess.run(f'"{bat}" >nul && set', shell=True, capture_output=True, text=True, errors="replace")
        env = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
        path = next((v for k, v in env.items() if k.upper() == "PATH"), "")
        cl = shutil.which("cl", path=path)
        if out.returncode == 0 and cl:
            env["DA_CL"] = cl
            return env
    return None


@functools.lru_cache(maxsize=None)
def compiler():
    """'clang++', 'g++', 'cl' or None; $CXX names another one that takes the same options."""
    named = os.environ.get("CXX", "")
    if shutil.which(named) and Path(named).stem.lower() != "cl":
        return named
    for c in ("clang++", "g++"):
        if shutil.which(c):
            return c
    return "cl" if _msvc() else None


def cache_dir(kind):
    """A directory for things the tests derive from the sources (create-on-demand), or None when caching is off."""
    named = os.environ.get("DAI_TEST_CACHE")
    if named == "off":
        return None
    root = Path(named) if named else Path(__file__).resolve().parents[1] / ".cache" / "tests"
    path = root / kind
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextlib.contextmanager
def alone(store, name):
    """One process at a time makes something costly in the cache; the others wait, and then find it done. store: a directory, or
    None for no cache (nobody waits). The maker touches its lock every few seconds: what a killed run left behind is taken
    over after half a minute."""
    lock = store / f"{name}.lock" if store else None
    while lock:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):               # (Windows: somebody is just taking it away)
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > 30:
                    lock.unlink()
            time.sleep(0.2)
    done = threading.Event()

    def beat():
        while not done.wait(5):
            with contextlib.suppress(OSError):
                os.utime(lock)
    if lock:
        threading.Thread(target=beat, daemon=True).start()
    try:
        yield
    finally:
        done.set()
        if lock:
            with contextlib.suppress(OSError):
                lock.unlink()


def publish(path, write):
    """Create a cache file in one step (write(temporary path)), so that a killed or parallel run never leaves half of one."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    os.close(fd)
    try:
        write(tmp)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def trim(files, size):
    """Of these cache files the ones used last stay, up to size bytes; those of the last hour always do (a parallel run may be
    about to read them)."""
    found = []
    for f in files:
        with contextlib.suppress(OSError):
            stat = f.stat()
            found.append((stat.st_mtime, stat.st_size, f))
    for when, length, f in sorted(found, key=lambda e: -e[0]):
        size -= length
        if size < 0 and when < time.time() - 3600:
            with contextlib.suppress(OSError):
                f.unlink()


def digest(*parts):
    """One hash over strings, bytes and files (Path: name-independent, by content)."""
    h = hashlib.sha256()
    for part in parts:
        data = part.read_bytes() if isinstance(part, Path) else part if isinstance(part, bytes) else str(part).encode()
        h.update(b"%d:" % len(data))
        h.update(data)
    return h.hexdigest()


@functools.lru_cache(maxsize=None)
def toolchain(name):
    """What tells one compiler from another: its real path, size and time."""
    path = os.path.realpath(shutil.which(name) or name)
    stat = os.stat(path)
    return f"{path}|{stat.st_size}|{stat.st_mtime_ns}"


def _dependencies(text):
    """The files of a make rule written by -MMD."""
    names = text.replace("\\\n", " ").split(":", 1)[1]
    return [n.replace("\0", " ") for n in names.replace("\\ ", "\0").split()]


def _cached_build(cmd, source, exe, roots):
    """Run cmd, or take its result from the cache.

    An entry is found in two steps, like ccache's direct mode: the first key is all that is known before the
    preprocessor runs (compiler, flags, source, the names in the include directories); it leads to the list of headers
    the compiler read, stored relative to those directories because half of them are a new temporary directory in
    every run. The entry holds if every one of them still has its content.
    """
    store = cache_dir("cxx")
    names = []
    for root in roots:
        names += sorted(p.name for p in root.iterdir()) if root.is_dir() else []
        names.append("|")
    flags = [f for f in cmd[1:] if f != "-I" and f not in {str(r) for r in roots}]
    key = digest("2", toolchain(cmd[0]), *flags, source, source.name, *names)

    def locate(dep):
        index, name = dep
        return Path(name) if index < 0 else roots[index] / name

    if store:
        for listing in store.glob(key[:24] + "-*.json"):
            try:
                entry = json.loads(listing.read_text(encoding="utf-8"))
                if all(digest(locate(d)) == h for d, h in entry["deps"]):
                    shutil.copy2(listing.with_suffix(".exe"), exe)
                    os.utime(listing)
                    return subprocess.CompletedProcess(cmd, 0, "", entry["stderr"])
            except (OSError, ValueError, KeyError):
                continue
    with tempfile.TemporaryDirectory() as tmp:
        made = os.path.join(tmp, "deps")
        run = subprocess.run([*cmd, "-MMD", "-MF", made, "-MT", "x", str(source), "-o", exe], capture_output=True, text=True)
        if run.returncode or not store:
            return run
        deps = []
        for name in _dependencies(Path(made).read_text(encoding="utf-8")):
            path = Path(name)
            found = [(i, str(path.relative_to(r))) for i, r in enumerate(roots) if path.is_relative_to(r)]
            dep = min(found, key=lambda f: len(f[1])) if found else (-1, str(path.resolve()))
            deps.append((dep, digest(path)))
    entry = store / f"{key[:24]}-{digest(*[h for _, h in deps])[:16]}.json"
    publish(entry.with_suffix(".exe"), lambda tmp: shutil.copy2(exe, tmp))
    publish(entry, lambda tmp: Path(tmp).write_text(json.dumps({"deps": deps, "stderr": run.stderr}), encoding="utf-8"))
    for old in sorted(store.glob("*.exe"), key=lambda p: p.stat().st_mtime, reverse=True)[64:]:
        old.unlink(missing_ok=True)
        old.with_suffix(".json").unlink(missing_ok=True)
    return run


def build(source, exe, includes, flags=(), opt="O1"):
    """Compile one file to exe; flags are clang / gcc warning options (cl builds with its own defaults), opt the level.
    Returns the CompletedProcess; its stderr holds the messages of either compiler."""
    c = compiler()
    if c != "cl":
        cmd = [c, "-std=c++20", f"-{opt}", *flags]
        for i in includes:
            cmd += ["-I", str(i)]
        return _cached_build(cmd, Path(source), str(exe), [Path(source).parent, *map(Path, includes)])
    return _msvc_build(source, exe, includes)


def build_library(source, includes=(), opt="O3", also=(), flags=()):
    """Compile one file to a shared library and return its path, for ctypes. It is loaded from where it is cached, or,
    with the cache off, from a directory that is left to the system's temporary files. also: files besides the headers
    next to it that it includes. flags: more options for clang and gcc. Raises RuntimeError with the compiler's messages, or when there is no compiler."""
    if compiler() is None:
        raise RuntimeError(NO_COMPILER)
    source = Path(source)
    roots = [source.parent, *map(Path, includes)]
    headers = [p for r in roots for p in sorted(r.glob("*.h"))]
    store = cache_dir("lib") or Path(tempfile.mkdtemp(prefix="dai-lib-"))
    c = compiler()
    key = digest(toolchain(c) if c != "cl" else _msvc()["DA_CL"], opt, *flags, source, *headers, *also)[:24]
    lib = store / f"{source.stem}-{key}{'.dll' if os.name == 'nt' else '.so'}"
    if not lib.exists():
        with tempfile.TemporaryDirectory() as tmp:
            made = os.path.join(tmp, "made" + lib.suffix)
            if c == "cl":
                run = _msvc_build(source, made, includes, library=True)
            else:
                cmd = [c, "-std=c++20", f"-{opt}", *flags, "-shared", *([] if os.name == "nt" else ["-fPIC", "-pthread"])]
                for i in includes:
                    cmd += ["-I", str(i)]
                run = subprocess.run([*cmd, str(source), "-o", made], capture_output=True, text=True)
            if run.returncode:
                raise RuntimeError(run.stderr)
            publish(lib, lambda t: shutil.copy2(made, t))
    return lib


def _msvc_build(source, exe, includes, library=False):
    env = _msvc()
    # /O2 with asserts of the iterators off: the takes are played for minutes of game time
    cmd = [env["DA_CL"], "/nologo", "/std:c++20", "/O2", "/EHsc", "/utf-8", "/w", "/bigobj", "/permissive-", "/D_USE_MATH_DEFINES"]
    cmd += [f"/I{i}" for i in includes]
    if library:
        cmd.append("/LD")
    out = exe if exe.lower().endswith((".exe", ".dll")) else exe + ".exe"
    r = subprocess.run([*cmd, str(source), f"/Fe{out}", f"/Fo{out}.obj"], env=env, capture_output=True, text=True,
                       errors="replace")
    if r.returncode:                                       # cl reports on stdout
        r.stderr = r.stdout + r.stderr
    return r


@functools.lru_cache(maxsize=None)
def bpy_command():
    """The command that runs a script with bpy (append the script's path and arguments), or None."""
    if importlib.util.find_spec("bpy") is not None:
        return (sys.executable,)
    named = os.environ.get("BLENDER") or shutil.which("blender")
    found = [named] if named else sorted(glob.glob(os.path.join(
        os.environ.get("ProgramFiles", r"C:\Program Files"), "Blender Foundation", "Blender *", "blender.exe")), reverse=True)
    for exe in found:
        if os.path.exists(exe):
            return (exe, "--background", "--factory-startup", "--python-exit-code", "1", "--python")
    return None


def run_bpy(script, *args):
    """Run script with args under bpy_command()."""
    cmd = list(bpy_command())
    own = cmd[0] == sys.executable
    return subprocess.run([*cmd, str(script), *([] if own else ["--"]), *map(str, args)], capture_output=True, text=True,
                          errors="replace")


def announce(what, why):
    """Say loudly that a check did not run."""
    print(f"\n*** NOT CHECKED: {what} ({why}) ***", file=sys.stderr, flush=True)


def needs_compiler(what):
    """Decorator: skip a test (loudly) where no compiler is found."""
    if compiler():
        return lambda test: test
    announce(what, NO_COMPILER)
    return unittest.skip(NO_COMPILER)


def needs_bpy(what):
    """Decorator: skip a test (loudly) where no bpy is found."""
    if bpy_command():
        return lambda test: test
    announce(what, NO_BPY)
    return unittest.skip(NO_BPY)


# warnings are errors in the tests that build an extract, except those an extract cannot help
STRICT = ("-Wall", "-Werror", "-Wno-unused-function", "-Wno-unused-variable", "-Wno-unused-const-variable",
          "-Wno-unknown-warning-option", "-Wno-subobject-linkage")
