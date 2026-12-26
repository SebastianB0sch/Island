"""Tests for the Fab pack importer (Tools/import_fab_nature.py) on made-up packs: no licensed file is needed."""

from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import import_fab_nature as importer  # noqa: E402
from dai import fab_nature, fab_props  # noqa: E402

LUXART = next(p for p in importer.PACKS if p.key == "luxart")


def package(*imports: tuple[str, int]) -> bytes:
    """A UE 5.x .uasset (legacy file version -8) with an import table naming these (name, number) packages."""
    names = ["Package", "/Script/CoreUObject", "None"] + [n for n, _ in imports]

    def string(text: str) -> bytes:
        return struct.pack("<i", len(text) + 1) + text.encode() + b"\0"

    def build(name_offset: int, import_offset: int) -> tuple[bytes, bytes, bytes]:
        head = struct.pack("<Iiiiii", 0x9E2A83C1, -8, 864, 522, 1012, 0) + struct.pack("<i", 0)
        head += struct.pack("<i", 0) + string("None") + struct.pack("<I", 0)
        head += struct.pack("<ii", len(names), name_offset) + struct.pack("<ii", 0, 0) + string("")
        head += struct.pack("<iiii", 0, 0, 0, 0) + struct.pack("<ii", len(imports), import_offset)
        table = b"".join(string(n) + b"\0" * 4 for n in names)
        rows = b"".join(struct.pack("<iiiiiiiiii", 1, 0, 0, 0, 0, 3 + i, number, 2, 0, 0)
                        for i, (_, number) in enumerate(imports))
        return head, table, rows

    head, table, _ = build(0, 0)
    return b"".join(build(len(head), len(head) + len(table)))


class ImportTableTests(unittest.TestCase):
    def test_numbered_names_are_put_back_together(self) -> None:
        # Unreal stores SM_Rock_4 as the name SM_Rock with the number 5
        self.assertEqual(importer.package_imports(package(("/Game/P/M_Stone", 0), ("/Game/P/SM_Rock", 5))),
                         {"/Game/P/M_Stone", "/Game/P/SM_Rock_4"})

    def test_other_files_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            importer.package_imports(b"\x89PNG" + b"\0" * 64)

    @unittest.skipUnless((Path(importer.CONTENT) / LUXART.folder / LUXART.marker).is_file(), "LuxArt pack not installed")
    def test_a_real_package(self) -> None:
        found, missing = importer.closure(importer.CONTENT, [f"/Game/{LUXART.folder}/Mesh/Trees/S_Tree_A"])
        self.assertIn(f"/Game/{LUXART.folder}/Shaders/Material_Instances/MI_Trunk", found)
        self.assertEqual(missing, [])


class InstallTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.donor, self.content = Path(tmp.name, "donor"), Path(tmp.name, "content")
        self.write("P/SM_A.uasset", package(("/Game/P/M_A", 0), ("/Engine/M_E", 0)))
        self.write("P/M_A.uasset", package(("/Game/Shared/T_A", 0)))
        self.write("Shared/T_A.uasset", package())
        self.write("P/SM_Unused.uasset", package())
        # how full this machine's disk is at the moment is not what is tested
        roomy = mock.patch.object(importer.shutil, "disk_usage", return_value=mock.Mock(free=1024 ** 4))
        roomy.start()
        self.addCleanup(roomy.stop)
        self.whole = importer.Pack("p", "Pack P", "main", "P", "SM_A.uasset")
        self.part = importer.Pack("p", "Pack P", "main", "P", "SM_A.uasset", ("SM_A",))

    def write(self, name: str, data: bytes) -> None:
        path = self.donor / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def install(self, pack, **options) -> str:
        self.out, self.err = StringIO(), StringIO()
        with redirect_stdout(self.out), redirect_stderr(self.err):
            return importer.install(pack, {"main": str(self.donor)}, str(self.content), **options)

    def files(self) -> set[str]:
        return {p.relative_to(self.content).as_posix() for p in self.content.rglob("*") if p.is_file()}

    def test_whole_folder(self) -> None:
        self.assertEqual((self.install(self.whole), self.err.getvalue()), ("installed", ""))
        self.assertEqual(self.files(), {"P/SM_A.uasset", "P/M_A.uasset", "P/SM_Unused.uasset", "P/SOURCE.txt"})
        self.assertEqual(self.install(self.whole), "present")

    def test_listed_meshes_bring_what_they_import(self) -> None:
        self.assertEqual((self.install(self.part), self.err.getvalue()), ("installed", ""))
        self.assertEqual(self.files(), {"P/SM_A.uasset", "P/M_A.uasset", "Shared/T_A.uasset", "P/SOURCE.txt"})

    def test_a_missing_dependency_is_refused(self) -> None:
        (self.donor / "Shared/T_A.uasset").unlink()
        self.assertEqual(self.install(self.part), "refused")
        self.assertIn("/Game/Shared/T_A", self.err.getvalue())
        self.assertFalse(self.content.exists())

    def test_dry_run_copies_nothing(self) -> None:
        self.install(self.whole, dry_run=True)
        self.assertIn("3 files", self.out.getvalue())
        self.assertFalse(self.content.exists())

    def test_an_absent_pack_is_skipped(self) -> None:
        self.assertEqual(self.install(importer.Pack("q", "Q", "main", "Q", "SM_Q.uasset")), "absent")

    def test_a_folder_git_would_track_is_refused(self) -> None:
        with mock.patch.object(importer, "git_would_track", return_value=True):
            self.assertEqual(self.install(self.whole), "refused")
        self.assertFalse(self.content.exists())

    def test_the_project_is_not_its_own_donor(self) -> None:
        # --force deletes the destination first, which here is the only copy
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            result = importer.install(self.whole, {"main": str(self.donor)}, str(self.donor), force=True)
        self.assertEqual(result, "refused")
        self.assertTrue((self.donor / "P/SM_A.uasset").is_file())

    def test_a_copy_cut_short_is_not_taken_for_an_install(self) -> None:
        copy, done = importer.shutil.copy2, []

        def full_after_two(source, target):
            if len(done) == 2:
                raise OSError("disk full")
            done.append(copy(source, target))

        with mock.patch.object(importer.shutil, "copy2", full_after_two), self.assertRaises(OSError):
            self.install(self.whole)
        self.assertEqual(self.install(self.whole), "installed")

    def test_a_full_disk_is_refused(self) -> None:
        with mock.patch.object(importer.shutil, "disk_usage", return_value=mock.Mock(free=10)):
            self.assertEqual(self.install(self.whole), "refused")
        self.assertEqual(self.files(), set())


class PackListTests(unittest.TestCase):
    def test_every_swapped_mesh_comes_from_a_pack_the_importer_knows(self) -> None:
        folders = tuple(f"/Game/{p.folder}/" for p in importer.PACKS)
        for module in (fab_nature, fab_props):
            for name, asset in module.ASSETS.items():
                self.assertTrue(asset["path"].startswith(folders), name)

    def test_every_pack_is_ignored_by_git(self) -> None:
        for pack in importer.PACKS:
            self.assertFalse(importer.git_would_track(str(Path(importer.CONTENT, pack.folder, "SOURCE.txt"))), pack.key)


if __name__ == "__main__":
    unittest.main()
