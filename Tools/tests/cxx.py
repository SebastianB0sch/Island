"""Find a C++ compiler for the tests that build parts of the module outside the engine, and a Python with bpy.

clang++ and g++ are taken from PATH. On Windows neither usually is, but the module itself cannot be built without
Visual Studio, so its cl.exe is there: vswhere names the installation and vcvars64.bat the environment. The tests that
read the exported takes back need bpy: this Python if it has the module, else an installed Blender in the background.

A test that cannot run says so on stderr as well as in the skip (announce): a skipped check reads like a pass in the
summary line, and these are the only automatic checks on foot sliding.
"""

import functools
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest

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
    """'clang++', 'g++', 'cl' or None."""
    for c in ("clang++", "g++"):
        if shutil.which(c):
            return c
    return "cl" if _msvc() else None


def build(source, exe, includes, flags=()):
    """Compile one file to exe; flags are clang / gcc warning options (cl builds with its own defaults).
    Returns the CompletedProcess; its stderr holds the messages of either compiler."""
    c = compiler()
    if c != "cl":
        cmd = [c, "-std=c++20", "-O1", *flags]
        for i in includes:
            cmd += ["-I", str(i)]
        return subprocess.run([*cmd, str(source), "-o", exe], capture_output=True, text=True)
    env = _msvc()
    # /O2 with asserts of the iterators off: the takes are played for minutes of game time
    cmd = [env["DA_CL"], "/nologo", "/std:c++20", "/O2", "/EHsc", "/utf-8", "/w", "/bigobj", "/permissive-", "/D_USE_MATH_DEFINES"]
    cmd += [f"/I{i}" for i in includes]
    out = exe if exe.lower().endswith(".exe") else exe + ".exe"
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
