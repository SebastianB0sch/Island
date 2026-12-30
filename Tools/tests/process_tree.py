"""A process with a child of its own, for the tests of the runners that must kill both when a step takes too long.

A timeout that has to outlast the start of two interpreters on a busy machine is seconds of waiting in every run. Here the
fixture says when it is up and patient_popen starts the runner's clock only then, so the timeout itself can be a blink.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

TIMEOUT = 0.1       # seconds the runner gives a fixture that has nothing left to do but sleep

# The words are put together here because a log quotes the command: only what was really printed may match.
_SLEEPER = """
import sys, time
print("-".join(["parent", "ready"]), flush=True)
print("-".join(["parent", "stderr"]), file=sys.stderr, flush=True)
open(sys.argv[1], "w").close()
time.sleep(60)
"""

_TREE = """
import subprocess, sys
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
with open(sys.argv[2], "w", encoding="utf-8") as handle:
    handle.write(str(child.pid))
""" + _SLEEPER


def sleeper(ready: Path) -> list[str]:
    """The command of a process that writes to both streams, creates ready and sleeps."""
    return [sys.executable, "-c", _SLEEPER, str(ready)]


def tree(ready: Path, pid_file: Path) -> list[str]:
    """The same with a long-lived child, whose PID is in pid_file by then."""
    return [sys.executable, "-c", _TREE, str(ready), str(pid_file)]


def patient_popen(ready: Path):
    """Patch Popen so that communicate() waits for ready before its timeout begins to run."""
    class Popen(subprocess.Popen):
        def communicate(self, input=None, timeout=None):
            deadline = time.monotonic() + 60
            while not ready.exists() and self.poll() is None and time.monotonic() < deadline:
                time.sleep(0.002)
            return super().communicate(input, timeout)

    return mock.patch.object(subprocess, "Popen", Popen)


def pid_alive(pid: int) -> bool:
    """Whether a process, not necessarily our child, still runs."""
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        # A killed orphan keeps its PID until init collects it, which can take seconds in a container.
        return Path(f"/proc/{pid}/stat").read_text(errors="replace").rpartition(")")[2].split()[0] not in "ZX"
    except (OSError, IndexError):
        return not os.path.exists("/proc/self/stat")  # gone meanwhile, or a system without /proc


def wait_until_dead(pid: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.005)
    return not pid_alive(pid)


def force_kill(pid: int) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
