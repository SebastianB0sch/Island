"""The cast import keeps the faces: a character is imported as a new asset, never over the old one.

UE 5.8 drops every morph target when an FBX with shape keys is imported over an existing skeletal mesh, and says
nothing. The characters stood on the island without blinking or moving their lips for weeks before anyone noticed.
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_water_engine import load_editor_module  # noqa: E402

PATH = "/Game/DuelAcademy/Characters/SK_Anime_Test"


class Skeleton:
    pass


class Mesh:
    def __init__(self, skeleton, morphs=()):
        self.props = {"skeleton": skeleton, "morph_targets": [mock.Mock(**{"get_name.return_value": n}) for n in morphs]}

    def get_name(self):
        return "SK_Anime_Test"

    def get_editor_property(self, name):
        return self.props[name]


class ImportCastMesh(unittest.TestCase):
    def setUp(self):
        self.I = load_editor_module("importer")
        self.skeleton = Skeleton()
        self.assets = {PATH: Mesh(self.skeleton)}
        self.over_existing = []
        self.options = []
        for target, name, new in (
                (self.I.C, "exists", lambda p: p in self.assets),
                (self.I.C, "load", self.assets.get),
                (self.I, "_backup_asset", self.backup),
                (self.I, "_restore_asset", self.restore),
                (self.I, "_drop_backup", lambda b: b and self.assets.pop(b)),
                (self.I, "_skeletal_mesh_options", lambda skeleton=None: self.options.append(skeleton)),
                (self.I, "_import_one", self.fbx)):
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.works = True

    def backup(self, path):
        if path not in self.assets:
            return None
        self.assets[path + "__DAOld"] = self.assets.pop(path)
        return path + "__DAOld"

    def restore(self, backup, path):
        if backup:
            self.assets[path] = self.assets.pop(backup)

    def fbx(self, _rel, _name, _options):
        self.over_existing.append(PATH in self.assets)
        if self.works == "raise":
            raise RuntimeError("importer")
        if not self.works:
            return None
        self.assets[PATH] = Mesh(self.skeleton, ["Blink"])
        return self.assets[PATH]

    def test_never_over_the_existing_mesh(self):
        mesh = self.I._import_cast_mesh("x.fbx", "SK_Anime_Test")
        self.assertEqual(self.over_existing, [False])
        self.assertEqual(self.assets, {PATH: mesh})

    def test_the_skeleton_of_the_takes_is_kept(self):
        self.I._import_cast_mesh("x.fbx", "SK_Anime_Test")
        self.assertEqual(self.options, [self.skeleton])

    def test_first_import_makes_its_own_skeleton(self):
        self.assets.clear()
        self.I._import_cast_mesh("x.fbx", "SK_Anime_Test")
        self.assertEqual(self.options, [None])

    def test_a_failed_import_puts_the_old_mesh_back(self):
        old = self.assets[PATH]
        self.works = False
        self.assertIsNone(self.I._import_cast_mesh("x.fbx", "SK_Anime_Test"))
        self.assertEqual(self.assets, {PATH: old})
        self.works = "raise"
        with self.assertRaises(RuntimeError):
            self.I._import_cast_mesh("x.fbx", "SK_Anime_Test")
        self.assertEqual(self.assets, {PATH: old})


class FaceCheck(unittest.TestCase):
    def check(self, morphs, per_lod):
        importer = load_editor_module("importer")
        unreal = mock.Mock()
        unreal.get_editor_subsystem.return_value.get_lod_count.return_value = len(per_lod)
        unreal.DACastTools.count_morphs.side_effect = lambda _mesh, lod: per_lod[lod]
        with mock.patch.object(importer, "unreal", unreal), mock.patch.object(importer.C, "error") as error:
            return importer._check_face_morphs(Mesh(None, morphs)), error.called

    def test_a_face_in_every_level_of_detail_passes(self):
        self.assertEqual(self.check(["Blink", "A"], [2, 2, 1]), (True, False))

    def test_a_missing_face_is_an_error(self):
        self.assertEqual(self.check([], [0, 0]), (False, True))
        self.assertEqual(self.check(["Blink"], [1, 0]), (False, True))      # frozen a few metres away


if __name__ == "__main__":
    unittest.main()
