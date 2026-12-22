"""The shipped duel engine, compiled outside Unreal and played.

Tools/tests/duel/build.py copies the duel sources (rules engine, effect runtime, opponent profiles, puzzles,
exams, decks, shop, collection and their self-tests) unmodified and builds them against small stand-ins for the Unreal types.
The resulting runner executes the same self-tests as the DA* automation tests plus whole AI-vs-AI duels and
duels with a randomised player. Skipped when no C++ compiler is installed.

    python -m unittest Tools.tests.test_duel_engine -v
"""

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "DuelAcademyIsland" / "Content"

_spec = importlib.util.spec_from_file_location("dai_duel_build", Path(__file__).resolve().parent / "duel" / "build.py")
duel_build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(duel_build)


@unittest.skipIf(duel_build.compiler() is None, "no C++ compiler")
class DuelEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.runner = duel_build.build(Path(cls._tmp.name))

    def play(self, *args):
        run = subprocess.run([str(self.runner), "--content", str(CONTENT), *args],
                             capture_output=True, text=True, errors="replace", timeout=300)
        self.assertEqual(run.returncode, 0, (run.stdout + run.stderr)[-6000:])
        return run.stdout

    def test_rules(self):
        self.play("rules")

    def test_card_effects(self):
        self.play("effects")

    def test_puzzles(self):
        self.play("puzzles")

    def test_timed_duels_follow_their_solutions(self):
        """Every documented line wins on its last step, and past Level 1 ordinary play does not."""
        self.assertIn("Puzzles: 100, 0 not solved", self.play("replay"))

    def test_exams(self):
        self.play("exams")

    def test_economy(self):
        """The -DAEconomySelfTest suite: packs, collection, ante, deck legality, duel rewards."""
        self.play("economy")

    def test_automation(self):
        """The DuelAcademy.* automation tests (opponents, puzzles, exams)."""
        self.play("automation")

    def test_duel_screen(self):
        """Whole duels, puzzles and practical exams through the shipped duel screen, by a scripted mouse and keyboard."""
        self.play("ui", "60")

    def test_every_card_effect(self):
        """Each scripted card, dealt with the cards it needs. "coverage 1500" also demands that every effect runs."""
        self.play("coverage", "4")

    def test_ai_duels_finish(self):
        self.play("selftest", "300")

    def test_interactive_duels_finish(self):
        self.play("interactive", "300")

    def test_arena(self):
        """The bench that compares two ways of playing: with the same AI on both sides it must run through."""
        self.assertIn("%", self.play("arena", "40"))

    def test_random_deck_duels_finish(self):
        """Random decks from every scripted card reach effects the shipped decks never combine."""
        self.play("stress", "300")


if __name__ == "__main__":
    unittest.main()
