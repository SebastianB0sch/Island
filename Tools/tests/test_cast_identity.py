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
            for arm in gait.STANCES[name]["arms"].values():
                self.assertTrue(len(arm["wrist"]) == len(arm["elbow"]) == 3 and [len(v) for v in arm["hand"]] == [3, 3], name)
                self.assertIn(arm["fingers"], hands.POSES)
        for cid in ("hero", "heroine"):
            self.assertIn(looks.LOOKS[cid]["stance"], gait.STANCES)

    def test_hand_poses_bend_like_hands(self):
        for name, pose in hands.POSES.items():
            self.assertEqual(set(pose), {*hands.FINGERS, "thumb"}, name)
            for finger in hands.FINGERS:
                self.assertTrue(all(0 <= a <= 95 for a in pose[finger][:3]), name)

    def test_published_idles_match_the_stances(self):
        """cast.json lists one A_Anime_<Name>_Idle per character with a stance: the importer only takes what it lists."""
        import json
        path = ROOT / "DuelAcademyIsland/SourceAssets/Data/cast.json"
        cast = json.loads(path.read_text())
        listed = {a["name"] for g in cast["groups"].values() for a in g["anims"].values()}
        for cid, mesh in cast["meshes"].items():
            if looks.LOOKS.get(cid, {}).get("stance"):
                self.assertIn(mesh["name"].replace("SK_", "A_", 1) + "_Idle", listed)

    def test_shoes_follow_the_outfit(self):
        kinds = {cid: footwear.of_entry(e, e["female"])["kind"] for cid, e in looks.LOOKS.items() if e.get("wear")}
        self.assertEqual(kinds["hero"], "boot")
        self.assertEqual(kinds["jaden"], "sneaker")
        self.assertEqual(kinds["alexis"], "boot")             # looks.KIT: knee boots, as drawn
        self.assertEqual(kinds["blair"], "loafer")
        self.assertEqual(kinds["sheppard"], "derby")


if __name__ == "__main__":
    unittest.main()
