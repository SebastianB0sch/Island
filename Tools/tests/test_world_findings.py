"""The list of accepted findings neither hides a new fault nor raises an alarm over a hand's breadth.

Every other check of the island speaks through Tools/worldtest/findings.py. If that let something pass, all of them would.
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "worldtest")]
import findings  # noqa: E402
from findings import Nearly  # noqa: E402

BENCH, VIEW, DOOR = "floating | SM_Bench at plaza (120, 340)", "open (rooms) | dorm (-10, 4) m", "door | SM_Door"
REASON = "meant to be so by the test"


class Ledger(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=findings.HERE)             # (the messages name the file from the project's folder)
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "toy.json"
        self.file.write_text(json.dumps({k: REASON for k in (BENCH, VIEW, DOOR)}), encoding="utf-8")
        patch = mock.patch.object(findings, "ACCEPTED", self.file.parent)
        patch.start()
        self.addCleanup(patch.stop)

    def said(self, *found, rules=None, **env):
        """What the check says of these findings ("rule | what", or that and a detail); "" when content."""
        ledger = findings.Findings("toy", rules)
        for f in found:
            key, detail = f if isinstance(f, tuple) else (f, "seen")
            ledger.add(*key.split(" | ", 1), detail)
        with mock.patch.dict(findings.os.environ, env), contextlib.redirect_stdout(io.StringIO()):
            try:
                ledger.verify(self)
            except AssertionError as error:
                return str(error)
        return ""

    def test_known_ones_pass_new_and_gone_ones_do_not(self):
        self.assertEqual(self.said(BENCH, VIEW, DOOR), "")
        text = self.said(BENCH, VIEW, DOOR, ("floating | SM_Lamp at plaza (0, 0)", "14 cm over the ground"))
        self.assertIn("1 new finding(s)", text)
        self.assertIn("SM_Lamp at plaza (0, 0): 14 cm over the ground", text)
        self.assertIn("--accept toy", text)
        text = self.said(BENCH, VIEW)
        self.assertIn("1 accepted finding(s) no longer occur", text)
        self.assertIn(DOOR, text)
        self.assertEqual(self.said(BENCH, rules=["floating"]), "", "entries of rules this check does not cover are not its business")

    def test_a_small_shift_is_the_same_place(self):
        self.assertEqual(self.said("floating | SM_Bench at plaza (145, 315)", "open (rooms) | dorm (-9, 5) m", DOOR), "")

    def test_what_is_not_the_same(self):
        for other in ("floating | SM_Bench at plaza (155, 340)",            # too far
                      "floating | SM_Bench at plaza (120, 340, 0)",         # another kind of place
                      "floating | SM_Bench at beach (120, 340)",
                      "floating | SM_Lamp at plaza (120, 340)",
                      "sunk | SM_Bench at plaza (120, 340)"):
            text = self.said(other, VIEW, DOOR)
            self.assertIn("1 new finding(s)", text, other)
            self.assertIn("1 accepted finding(s) no longer", text, other)
        self.assertIn("1 new finding(s)", self.said(BENCH, VIEW, "door | SM_Door_B"))
        # a second bench beside the accepted one is new, wherever the first went
        for first in (BENCH, "floating | SM_Bench at plaza (118, 340)"):
            text = self.said(first, "floating | SM_Bench at plaza (125, 340)", VIEW, DOOR)
            self.assertIn("1 new finding(s)", text)
            self.assertIn("(125, 340)", text)

    def test_nearly_a_fault(self):
        """Just short of the limit: no new finding, but an accepted one is not gone either."""
        self.assertEqual(self.said((BENCH, Nearly("a bit")), VIEW, DOOR, ("floating | SM_Lamp at plaza (0, 0)", Nearly("a bit"))), "")
        lamp = "floating | SM_Lamp at plaza (0, 0)"
        for two in ([(lamp, Nearly("a bit")), (lamp, "much")], [(lamp, "much"), (lamp, Nearly("a bit"))]):
            self.assertIn("much", self.said(BENCH, VIEW, DOOR, *two))

    def test_what_the_message_says(self):
        """What the rule means, and how to look at the place."""
        self.file.unlink()
        text = self.said("floating | SM_Lamp at plaza (10, -20, 3800)", rules={"floating": "it hangs in the air", "sunk": "it is too deep"})
        self.assertIn("'floating' means: it hangs in the air", text)
        self.assertNotIn("too deep", text)
        self.assertIn("render.py --of 10 -20 3800", text)

    def test_accepting(self):
        """What is new gets the new reason, what only moved keeps its own, what is gone goes."""
        env = {"DAI_ACCEPT": "toy", "DAI_ACCEPT_REASON": "looked at it, all well"}
        new, there = "floating | SM_Lamp at plaza (0, 0)", "floating | SM_Bench at plaza (110, 350)"
        self.said(there, VIEW, new, ("floating | SM_Rock at plaza (0, 0)", Nearly("a bit")), **env)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {there: REASON, VIEW: REASON, new: env["DAI_ACCEPT_REASON"]})
        before = self.file.read_bytes()
        self.assertIn("1 new", self.said(there, VIEW, new, DOOR, **{**env, "DAI_ACCEPT": "another"}))
        self.assertEqual(self.file.read_bytes(), before, "another list was meant")
        toy = findings.Findings("toy")                                      # a test that plants its own list must not overwrite the real one
        toy.accepted = {DOOR: REASON}
        with mock.patch.dict(findings.os.environ, env), self.assertRaises(ValueError):
            toy.verify(self)
        self.assertEqual(self.file.read_bytes(), before)

    def test_a_reason_and_a_known_rule_are_needed(self):
        with self.assertRaises(ValueError):
            findings.Findings("toy", ["floating"]).add("flaoting", "SM_Bench")
        self.file.write_text(json.dumps({BENCH: "ok"}), encoding="utf-8")
        with self.assertRaises(ValueError):
            findings.Findings("toy")

    def test_the_real_lists(self):
        """Every entry says why it may stay in words of its own, and none stands there twice under two nearly equal places."""
        for path in sorted((findings.HERE / "accepted").glob("*.json")):
            pairs = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=list)
            keys = [k for k, _ in pairs]
            self.assertEqual(len(keys), len(set(keys)), path.name)
            for key, reason in pairs:
                self.assertRegex(key, r"^\S.* \| \S", path.name)
                self.assertGreater(len(reason.split()), 3, f"{path.name}: {key}: '{reason}' does not say why")


if __name__ == "__main__":
    unittest.main()
