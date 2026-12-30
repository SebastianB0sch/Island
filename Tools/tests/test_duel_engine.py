"""The shipped duel engine, compiled outside Unreal and played.

Tools/tests/duel/build.py copies the duel sources (rules engine, effect runtime, opponent profiles, puzzles,
exams, decks, shop, collection and their self-tests) unmodified and builds them against small stand-ins for the Unreal types.
The resulting runner executes the same self-tests as the DA* automation tests plus whole AI-vs-AI duels and
duels with a randomised player. Skipped when no C++ compiler is installed.

    python -m unittest Tools.tests.test_duel_engine -v
"""

import importlib.util
import json
import os
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "DuelAcademyIsland" / "Content"
SCRIPTS = CONTENT / "Data" / "Effects" / "scripts"

_spec = importlib.util.spec_from_file_location("dai_duel_build", Path(__file__).resolve().parent / "duel" / "build.py")
duel_build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(duel_build)


# What each test plays; a pair (arguments, shares) is played in that many processes, which together do what one would.
# The longest come first, because the tests start in this order.
PLAYS = {
    "test_duel_screen": (("ui", "60"), 4),
    "test_every_card_effect": (("coverage", "4"), 2),
    "test_random_deck_duels_finish": (("stress", "300"), 1),
    "test_ai_duels_finish": (("selftest", "300"), 1),
    "test_interactive_duels_finish": (("interactive", "300"), 1),
    "test_arena": (("arena", "40"), 1),
    "test_puzzles": (("puzzles",), 1),
    "test_rules": (("rules",), 1),
    "test_timed_duels_follow_their_solutions": (("replay",), 1),
    "test_economy": (("economy",), 1),
    "test_card_effects": (("effects",), 1),
    "test_exams": (("exams",), 1),
    "test_automation": (("automation",), 1),
    "test_editor_sees_edited_scripts": (("reload",), 1),
}


@unittest.skipIf(duel_build.compiler() is None, "no C++ compiler")
class DuelEngineTests(unittest.TestCase):
    """All suites are started together, one per core, and each test waits for its own."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.runner = duel_build.build(Path(cls._tmp.name))
        cls.pool = ThreadPoolExecutor(os.cpu_count() or 2)
        cls.addClassCleanup(cls.pool.shutdown, cancel_futures=True)
        cls.runs = {test: [cls.pool.submit(cls.start, *args, *([f"{i}/{shares}"] if shares > 1 else [])) for i in range(shares)]
                    for test, (args, shares) in PLAYS.items()}

    @classmethod
    def start(cls, *args):
        with tempfile.TemporaryDirectory(dir=cls._tmp.name) as own:        # what a suite saves is its own
            return subprocess.run([str(cls.runner), "--content", str(CONTENT), *args], env={**os.environ, "TMPDIR": own},
                                  capture_output=True, text=True, errors="replace", timeout=300)

    def play(self):
        """The output of this test's suite, which must have passed."""
        out = ""
        for future in self.runs[self._testMethodName]:
            run = future.result()
            self.assertEqual(run.returncode, 0, (run.stdout + run.stderr)[-6000:])
            out += run.stdout
        return out

    def test_rules(self):
        self.play()

    def test_card_effects(self):
        self.play()

    def test_puzzles(self):
        self.play()

    def test_timed_duels_follow_their_solutions(self):
        """Every documented line wins on its last step, and past Level 1 ordinary play does not."""
        self.assertIn("Puzzles: 100, 0 not solved", self.play())

    def test_exams(self):
        self.play()

    def test_economy(self):
        """The -DAEconomySelfTest suite: packs, collection, ante, deck legality, duel rewards."""
        self.play()

    def test_automation(self):
        """The DuelAcademy.* automation tests (opponents, puzzles, exams)."""
        self.play()

    def test_duel_screen(self):
        """Whole duels, puzzles and practical exams through the shipped duel screen, by a scripted mouse and keyboard."""
        out = self.play()
        self.assertEqual(sum(map(int, re.findall(r"Duel UI: (\d+) of", out))), 60, "the shares are not the whole")
        self.assertEqual(sum(map(int, re.findall(r"Timed duels: (\d+) of", out))), 100, "the shares are not the whole")

    def test_every_card_effect(self):
        """Each scripted card, dealt with the cards it needs. "coverage 1500" also demands that every effect runs."""
        cards = [json.loads(path.read_text(encoding="utf-8"))["scripts"] for path in SCRIPTS.glob("*.json")]
        active = sum(any("continuous" not in script["trigger"] for script in scripts) for scripts in cards)
        self.assertEqual(sum(map(int, re.findall(r"effects of (\d+) cards", self.play()))), active, "the shares are not the whole")

    def test_ai_duels_finish(self):
        self.play()

    def test_interactive_duels_finish(self):
        self.play()

    def test_arena(self):
        """The bench that compares two ways of playing: with the same AI on both sides it must run through."""
        self.assertIn("%", self.play())

    def test_random_deck_duels_finish(self):
        """Random decks from every scripted card reach effects the shipped decks never combine."""
        self.play()

    def test_editor_sees_edited_scripts(self):
        """Duels share the parsed card scripts; in the editor a script saved between two duels still counts for the next."""
        self.play()


if __name__ == "__main__":
    unittest.main()
