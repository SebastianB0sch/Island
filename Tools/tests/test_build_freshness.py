"""Tests for the fresh-content gate and the Win64 packaging wrapper.

These run without Unreal or Blender, like the rest of the pipeline tests: they
build a small fake project tree and exercise the manifest -> output mapping,
the mtime gate and the Build Island log checks.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import build_freshness  # noqa: E402
import package_win64  # noqa: E402


def write_file(path: Path, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def make_project(root: Path) -> Path:
    """A minimal SourceAssets tree plus every generated output it implies."""
    project = root / "DuelAcademyIsland"
    source = project / "SourceAssets"
    data = source / "Data"

    source_files = [
        "Meshes/Locations/test/SM_Test.fbx",
        "Meshes/Characters/Anime/SK_Test.fbx",
        "Meshes/Characters/Anime/A_Test_Idle.fbx",
        "Meshes/Characters/Anime/SK_Test_Disk.fbx",
        "Meshes/Characters/SK_Student.fbx",
        "Meshes/Characters/A_Student_Idle.fbx",
        "Textures/T_Test.png",
        "Audio/A_Test.wav",
    ]
    for relative in source_files:
        write_file(source / relative)

    write_file(data / "assets.json", json.dumps([
        {"name": "SM_Test", "folder": "Locations/test",
         "file": "Meshes/Locations/test/SM_Test.fbx", "nanite": False},
    ]))
    write_file(data / "cast.json", json.dumps({
        "player": "hero",
        "player_female": "heroine",
        "groups": {
            "VroidC": {
                "skeleton_mesh": "SK_Test",
                "anims": {
                    "Idle": {"name": "A_Test_Idle",
                             "file": "Meshes/Characters/Anime/A_Test_Idle.fbx"},
                },
                "duel_disk": {"name": "SK_Test_Disk",
                              "file": "Meshes/Characters/Anime/SK_Test_Disk.fbx"},
            },
        },
        "meshes": {
            "hero": {"name": "SK_Test", "group": "VroidC",
                     "file": "Meshes/Characters/Anime/SK_Test.fbx"},
        },
    }))
    write_file(data / "character.json", json.dumps({
        "mesh": "Meshes/Characters/SK_Student.fbx",
        "anims": {"Idle": "Meshes/Characters/A_Student_Idle.fbx"},
    }))
    write_file(data / "layout.json", "{}")
    write_file(data / "materials.json", "{}")
    write_file(data / "water.json", "{}")

    outputs = build_freshness.expected_outputs(project)
    for output in outputs:
        write_file(output, "generated")
    return project


def set_times(project: Path, source_time: float, output_time: float) -> None:
    project = project.resolve()
    source_root = project / "SourceAssets"
    for path in source_root.rglob("*"):
        if path.is_file():
            os.utime(path, (source_time, source_time))
    for output, sources in build_freshness.expected_outputs(project).items():
        # Keep source files at source_time even when the same file feeds several outputs.
        for source in sources:
            os.utime(source, (source_time, source_time))
        os.utime(output, (output_time, output_time))


class FreshnessTests(unittest.TestCase):
    def test_expected_outputs_follow_the_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            outputs = build_freshness.expected_outputs(project)
            content = project / "Content" / "DuelAcademy"

            self.assertIn(content / "Maps" / "DuelAcademyIsland.umap", outputs)
            self.assertIn(content / "Meshes" / "Locations" / "test" / "SM_Test.uasset", outputs)
            self.assertIn(content / "Characters" / "SK_Test.uasset", outputs)
            self.assertIn(content / "Characters" / "A_Test_Idle.uasset", outputs)
            self.assertIn(content / "Characters" / "SK_Test_Disk.uasset", outputs)
            self.assertIn(content / "Characters" / "SK_Student.uasset", outputs)
            self.assertIn(content / "Characters" / "A_Student_Idle.uasset", outputs)
            self.assertIn(content / "Textures" / "T_Test.uasset", outputs)
            self.assertIn(content / "Audio" / "A_Test.uasset", outputs)

    def test_fresh_when_outputs_are_newer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            set_times(project, 1_700_000_000, 1_700_001_000)
            self.assertEqual(build_freshness.check_content(project), [])

    def test_stale_map_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            set_times(project, 1_700_000_000, 1_700_001_000)
            map_path = project / "Content" / "DuelAcademy" / "Maps" / "DuelAcademyIsland.umap"
            os.utime(map_path, (1_600_000_000, 1_600_000_000))

            issues = build_freshness.check_content(project)
            self.assertTrue(any(issue.output == map_path.resolve() for issue in issues))

    def test_missing_generated_asset_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            set_times(project, 1_700_000_000, 1_700_001_000)
            hero = project / "Content" / "DuelAcademy" / "Characters" / "SK_Test.uasset"
            hero.unlink()

            issues = build_freshness.check_content(project)
            self.assertTrue(any(issue.output == hero.resolve() and "missing" in issue.reason
                                for issue in issues))

    def test_new_layout_makes_the_map_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            set_times(project, 1_700_000_000, 1_700_001_000)
            layout = project / "SourceAssets" / "Data" / "layout.json"
            os.utime(layout, (1_700_002_000, 1_700_002_000))

            issues = build_freshness.check_content(project)
            map_issue = next(issue for issue in issues
                             if issue.output == (project / "Content" / "DuelAcademy" / "Maps" /
                                                 "DuelAcademyIsland.umap").resolve())
            self.assertIn("layout.json", map_issue.reason)

    def test_new_fab_tables_make_the_map_stale(self) -> None:
        # the swap happens while the level is placed: an edited table with the old map is an old island
        for relative in ("Tools/dai/fab_props.py", "DuelAcademyIsland/Content/Python/duel_academy/fab_materials.py"):
            with tempfile.TemporaryDirectory() as tmp:
                project = make_project(Path(tmp))
                set_times(project, 1_700_000_000, 1_700_001_000)
                table = write_file(Path(tmp) / relative)
                os.utime(table, (1_700_002_000, 1_700_002_000))
                issues = build_freshness.check_content(project)
                self.assertEqual([issue.output.name for issue in issues], ["DuelAcademyIsland.umap"], relative)

    def test_cli_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            set_times(project, 1_700_000_000, 1_700_001_000)
            with redirect_stdout(StringIO()):
                self.assertEqual(build_freshness.main(["--project", str(project)]), 0)

            map_path = project / "Content" / "DuelAcademy" / "Maps" / "DuelAcademyIsland.umap"
            os.utime(map_path, (1_600_000_000, 1_600_000_000))
            with redirect_stdout(StringIO()):
                self.assertEqual(build_freshness.main(["--project", str(project)]), 1)


class ContentBuildLogTests(unittest.TestCase):
    def test_success_marker_is_accepted(self) -> None:
        package_win64.validate_content_build_log(
            "[DuelAcademy] headless build succeeded\n"
        )

    def test_failed_build_is_rejected(self) -> None:
        with self.assertRaises(package_win64.PackageError):
            package_win64.validate_content_build_log(
                "[DuelAcademy] headless build FAILED\n"
            )

    def test_missing_native_module_is_rejected(self) -> None:
        with self.assertRaises(package_win64.PackageError):
            package_win64.validate_content_build_log(
                "C++ module DuelAcademyIsland not loaded - gameplay actors will be skipped.\n"
                "[DuelAcademy] headless build succeeded\n"
            )

    def test_python_errors_are_rejected(self) -> None:
        with self.assertRaises(package_win64.PackageError):
            package_win64.validate_content_build_log(
                "LogPython: Error: [DuelAcademy] mesh import incomplete\n"
                "[DuelAcademy] headless build succeeded\n"
            )

    def test_missing_success_marker_is_rejected(self) -> None:
        with self.assertRaises(package_win64.PackageError):
            package_win64.validate_content_build_log("LogPython: Display: script ended\n")


class CommandTests(unittest.TestCase):
    def test_editor_build_target(self) -> None:
        command = package_win64.editor_build_command(Path("C:/UE"), Path("C:/Proj"))
        self.assertTrue(any(arg == "DuelAcademyIslandEditor" for arg in command))
        self.assertTrue(any(arg == "Win64" for arg in command))
        self.assertTrue(any(arg == "Development" for arg in command))
        self.assertTrue(any(arg.startswith("-project=") for arg in command))

    def test_content_build_is_headless_and_logged(self) -> None:
        command = package_win64.content_build_command(
            Path("C:/UE"), Path("C:/Proj"), Path("C:/logs/build.log"))
        self.assertTrue(any("build_island_cli.py" in arg for arg in command))
        self.assertIn("-unattended", command)
        self.assertTrue(any(arg.startswith("-abslog=") for arg in command))

    def test_buildcookrun_is_clean_and_uses_the_fresh_archive(self) -> None:
        command = package_win64.buildcookrun_command(
            Path("C:/UE"), Path("C:/Proj"), "Shipping", Path("C:/Out"))
        self.assertIn("BuildCookRun", command)
        self.assertIn("-clean", command)
        self.assertIn("-cook", command)
        self.assertIn("-clientconfig=Shipping", command)
        self.assertIn("-map=/Game/DuelAcademy/Maps/DuelAcademyIsland", command)
        self.assertTrue(any(arg == "-archivedirectory=C:\\Out" or arg == "-archivedirectory=C:/Out"
                            for arg in command))

    def test_archive_verification_requires_exe_and_cooked_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp)
            write_file(archive / "DuelAcademyIsland.exe")
            write_file(archive / "DuelAcademyIsland" / "Content" / "Paks" / "game.utoc")
            package_win64.verify_archive(archive)

            (archive / "DuelAcademyIsland" / "Content" / "Paks" / "game.utoc").unlink()
            with self.assertRaises(package_win64.PackageError):
                package_win64.verify_archive(archive)


if __name__ == "__main__":
    unittest.main()
