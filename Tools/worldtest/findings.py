"""What a check of the island found, against what is known and accepted.

    found = Findings("placement")                     # Tools/worldtest/accepted/placement.json
    found.add("floating", "SM_Bench_A at plaza (120, 340)", "stands 14 cm over the ground")
    found.verify(self)                                # fails on every finding that is not accepted

The accepted file maps "rule | what" to the reason why it may stay. An entry that no longer occurs fails as well, so the
list only ever shrinks by itself. A place in a key ("(120, 340)" in cm, "(1, 3) m") names the same thing while it is within
SAME_PLACE of it: a new export or a hill a hand higher is no new finding. To accept what a test reports, after looking at it:

    python Tools/worldtest/findings.py --accept placement "why these may stay"

which runs the tests of that name and adds what they newly report; entries that are gone are dropped.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ACCEPTED = HERE / "accepted"
SHOWN = int(os.environ.get("DAI_SHOWN", 40))
SAME_PLACE = {"": 30.0, " m": 1.0}                               # how far one place may lie from another, along each axis
PLACE = re.compile(r"\((-?\d+(?:, -?\d+){1,2})\)( m\b)?")


def _place(key):
    """A key without the numbers of its places, and these."""
    found = PLACE.findall(key)
    return PLACE.sub(r"()\2", key), [([int(n) for n in numbers.split(", ")], SAME_PLACE[unit]) for numbers, unit in found]


def moved(new, gone):
    """{new key: gone key} for those that differ in their places alone, and by little; the nearest first, each once."""
    rows, pairs = {}, []
    for k in gone:
        rows.setdefault(_place(k)[0], []).append(k)
    for k in new:
        what, at = _place(k)
        for old in rows.get(what, []) if at else []:
            far = [max((abs(a - b) for a, b in zip(p, q)), default=0) / limit if len(p) == len(q) else 9
                   for (p, limit), (q, _) in zip(at, _place(old)[1])]
            if max(far) <= 1:
                pairs.append((max(far), k, old))
    same = {}
    for _, k, old in sorted(pairs):
        if k not in same and old not in same.values():
            same[k] = old
    return same


class Nearly(str):
    """A detail of what is just short of a fault: it keeps an accepted finding alive, and is no new one. So a value at the
    limit does not come and go with every new export."""


def said(whole, detail):
    """The detail of a finding, or of one that is only near the limit."""
    return detail if whole else Nearly(detail)


class Findings:
    """rules: the rules this object covers; several test methods can share one file if each names its own rules. A dictionary
    says of each what it means to the player, for the message."""

    def __init__(self, name, rules=None):
        self.name, self.rules, self.found = name, rules, {}
        self.path = ACCEPTED / f"{name}.json"
        self.accepted = self._stored()
        for key, reason in self.accepted.items():
            if not isinstance(reason, str) or len(reason) < 10:
                raise ValueError(f"{self.path.name}: '{key}' needs a reason")

    def _stored(self):
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def add(self, rule, what, detail=""):
        """what: a name that stays the same as long as the fault does (mesh, actor and place; no measured numbers)."""
        if self.rules is not None and rule not in self.rules:
            raise ValueError(f"rule {rule} is not one of {self.rules}")
        key = f"{rule} | {what}"
        if key not in self.found or isinstance(self.found[key], Nearly) and not isinstance(detail, Nearly):
            self.found[key] = detail

    def _mine(self, key):
        return self.rules is None or key.split(" | ", 1)[0] in self.rules

    def verify(self, test):
        new = {k: d for k, d in self.found.items() if k not in self.accepted}
        gone = [k for k in self.accepted if k not in self.found and self._mine(k)]
        same = moved(new, gone)
        new = {k: d for k, d in new.items() if k not in same and not isinstance(d, Nearly)}
        gone = [k for k in gone if k not in same.values()]
        reason = os.environ.get("DAI_ACCEPT_REASON")
        if reason and os.environ.get("DAI_ACCEPT") == self.name:
            if self.accepted != self._stored():
                raise ValueError(f"{self.path.name} was not read from the file: a test that plants its own list needs another name")
            now = {old: k for k, old in same.items()}
            kept = {now.get(k, k): r for k, r in self.accepted.items() if k not in gone}
            kept.update(dict.fromkeys(new, reason))
            ACCEPTED.mkdir(exist_ok=True)
            self.path.write_text(json.dumps(dict(sorted(kept.items())), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            print(f"{self.name}: {len(new)} accepted, {len(gone)} dropped")
            return
        lines = [f"  {k}{': ' + d if d else ''}" for k, d in new.items()]
        more = [f"  ... and {len(lines) - SHOWN} more"] if len(lines) > SHOWN else []
        text = []
        if new:
            means = {r: self.rules[r] for r in dict.fromkeys(k.split(" | ", 1)[0] for k in new)} if isinstance(self.rules, dict) else {}
            lines = [*lines[:SHOWN], *more, *(f"  '{r}' means: {m}" for r, m in means.items())]
            place = next((p for p, unit in PLACE.findall("\n".join([*new, *map(str, new.values())])) if not unit and p.count(",") == 2), None)
            if place:
                lines.append(f"  To see such a place: python Tools/worldtest/render.py --of {place.replace(',', '')}")
            text.append(f"{len(new)} new finding(s), which the last change to the island (or to this check) brought:\n" + "\n".join(lines))
        if gone:
            text.append(f"{len(gone)} accepted finding(s) no longer occur, so something was repaired, moved or taken away; take them out of {self.path.relative_to(HERE.parents[1]).as_posix()}:\n"
                        + "\n".join(f"  {k}" for k in gone[:SHOWN]))
        if text:
            test.fail("\n".join(text) + f"\nRepair what is new; if it is meant to be so, accept it after looking (this also drops what is gone):\n"
                      f"  python Tools/worldtest/findings.py --accept {self.name} \"why it may stay\"")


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
