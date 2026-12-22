"""What tells the cast apart - faces (looks.FACES), stances (gait.STANCES), shoes (footwear.of_entry) - without Blender."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools"))
try:
    from dai.anime import footwear, gait, hands, looks
except ImportError as exc:  # numpy / mathutils missing (plain CI python)
    footwear, WHY = None, str(exc)


@unittest.skipIf(footwear is None, "needs numpy and Blender's mathutils")
class CastIdentity(unittest.TestCase):
    def test_every_regular_has_a_face_of_its_own(self):
        shapes = [str(sorted(v[0].items())) for v in looks.FACES.values()]
        self.assertEqual(len(shapes), len(set(shapes)))
        for cid in ("jaden", "syrus", "chumley", "bastion", "chazz", "zane", "alexis", "jasmine", "mindy", "crowler"):
            self.assertIn(cid, looks.FACES)

    def test_stances_exist_and_are_complete(self):
        for cid, name in looks.STANCE.items():
            self.assertIn(cid, looks.LOOKS)
            for wrist, bend, hand in gait.STANCES[name]["arms"].values():
                self.assertTrue(len(wrist) == len(bend) == len(hand) == 3, name)
            for hand in gait.STANCES[name]["hands"]:
                self.assertIn(hand, hands.HANDS)
        for cid in ("hero", "heroine"):
            self.assertIn(looks.LOOKS[cid]["stance"], gait.STANCES)

    def test_hand_poses_bend_like_hands(self):
        for name, pose in hands.HANDS.items():
            for joints in pose["curl"].values():
                self.assertTrue(all(0 <= a <= 95 for a in joints), name)
            self.assertLessEqual(pose["curl"]["index"][0], pose["curl"]["pinky"][0], name)
        for pair in hands.TAKE_HANDS.values():
            self.assertTrue(set(pair) <= set(hands.HANDS))

    def test_shoes_follow_the_outfit(self):
        kinds = {cid: footwear.of_entry(e, e["female"])["kind"] for cid, e in looks.LOOKS.items() if e.get("wear")}
        self.assertEqual(kinds["hero"], "boot")
        self.assertEqual(kinds["jaden"], "sneaker")
        self.assertEqual(kinds["alexis"], "loafer")
        self.assertEqual(kinds["bastion"], "derby")


if __name__ == "__main__":
    unittest.main()
