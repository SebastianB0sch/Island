"""What a check of the island found, against what is known and accepted.

    found = Findings("placement")                     # Tools/worldtest/accepted/placement.json
    found.add("floating", "SM_Bench_A at plaza (120, 340)", "stands 14 cm over the ground")
    found.verify(self)                                # fails on every finding that is not accepted

The accepted file maps "rule | what" to the reason why it may stay. An entry that no longer occurs fails as well, so the
list only ever shrinks by itself. To accept what a test reports, after looking at it:

    python Tools/worldtest/findings.py --accept placement "why these may stay"

which runs the tests of that name and adds what they newly report; entries that are gone are dropped.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ACCEPTED = HERE / "accepted"
SHOWN = int(os.environ.get("DAI_SHOWN", 40))


class Findings:
    """rules: the rules this object covers; several test methods can share one file if each names its own rules."""

    def __init__(self, name, rules=None):
        self.name, self.rules, self.found = name, rules, {}
        self.path = ACCEPTED / f"{name}.json"
        self.accepted = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        for key, reason in self.accepted.items():
            if not isinstance(reason, str) or len(reason) < 10:
                raise ValueError(f"{self.path.name}: '{key}' needs a reason")

    def add(self, rule, what, detail=""):
        """what: a name that stays the same as long as the fault does (mesh, actor and place; no measured numbers)."""
        if self.rules is not None and rule not in self.rules:
            raise ValueError(f"rule {rule} is not one of {self.rules}")
        self.found.setdefault(f"{rule} | {what}", detail)

    def _mine(self, key):
        return self.rules is None or key.split(" | ", 1)[0] in self.rules

    def verify(self, test):
        new = {k: d for k, d in self.found.items() if k not in self.accepted}
        gone = [k for k in self.accepted if k not in self.found and self._mine(k)]
        reason = os.environ.get("DAI_ACCEPT_REASON")
        if reason and os.environ.get("DAI_ACCEPT") == self.name:
            kept = {k: r for k, r in self.accepted.items() if k not in gone}
            kept.update(dict.fromkeys(new, reason))
            ACCEPTED.mkdir(exist_ok=True)
            self.path.write_text(json.dumps(dict(sorted(kept.items())), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            print(f"{self.name}: {len(new)} accepted, {len(gone)} dropped")
            return
        lines = [f"  {k}{': ' + d if d else ''}" for k, d in new.items()]
        more = [f"  ... and {len(lines) - SHOWN} more"] if len(lines) > SHOWN else []
        text = []
        if new:
            text.append(f"{len(new)} new finding(s):\n" + "\n".join(lines[:SHOWN] + more))
        if gone:
            text.append(f"{len(gone)} accepted finding(s) no longer occur; take them out of {self.path.relative_to(HERE.parents[1]).as_posix()}:\n"
                        + "\n".join(f"  {k}" for k in gone[:SHOWN]))
        if text:
            test.fail("\n".join(text) + f"\nTo accept them after looking: python Tools/worldtest/findings.py --accept {self.name} \"why\"")


def main(argv):
    import subprocess
    if len(argv) != 3 or argv[0] != "--accept" or len(argv[2]) < 10:
        print(__doc__)
        return 2
    test = HERE.parent / "tests" / f"test_world_{argv[1]}.py"
    # (one class after another in one process: they rewrite the same file)
    return subprocess.run([sys.executable, str(test)], env={**os.environ, "DAI_ACCEPT": argv[1], "DAI_ACCEPT_REASON": argv[2]}).returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
