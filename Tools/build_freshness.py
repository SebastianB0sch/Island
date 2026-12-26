"""Verify that the generated Unreal content is newer than its SourceAssets inputs.

`DuelAcademyIsland/Content/DuelAcademy` is produced by the editor build
(`Duel Academy > Build Island`) and is ignored by git.  A package can therefore
look successful while cooking a map or cast from days ago.  This module derives
the expected generated assets from the same manifests the importer uses
(`assets.json`, `cast.json`, `character.json`, Textures/ and Audio/) and checks
that every output exists and is not older than its newest source.

Used by `Tools/package_win64.py` between the content build and BuildCookRun.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROJECT = REPO_ROOT / "DuelAcademyIsland"

# Two seconds absorbs the coarser timestamp resolution some filesystems use;
# anything older than that is a genuinely stale build.
TOLERANCE_SECONDS = 2.0

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tga"}
CONTENT_ROOT = Path("Content/DuelAcademy")
MAP_REL = CONTENT_ROOT / "Maps" / "DuelAcademyIsland.umap"
MPC_REL = CONTENT_ROOT / "Materials" / "MPC_DuelAcademy.uasset"


class ContentManifestError(RuntimeError):
    """A build manifest is missing or cannot be understood."""


@dataclass(frozen=True)
class Issue:
    """One generated asset that is missing, stale, or has a missing source."""

    output: Path
    reason: str


def _load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ContentManifestError(f"missing build input: {path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ContentManifestError(f"cannot read build input {path}: {exc}") from exc


def _source_path(project: Path, relative: str, label: str) -> Path:
    """Resolve a manifest path inside SourceAssets and reject escapes."""
    source_root = (project / "SourceAssets").resolve()
    path = (source_root / relative).resolve()
    if not path.is_relative_to(source_root):
        raise ContentManifestError(f"{label}: path escapes SourceAssets: {relative!r}")
    return path


def _add(outputs: dict[Path, list[Path]], output: Path,
         *sources: Path | Iterable[Path]) -> None:
    key = output.resolve()
    bucket = outputs.setdefault(key, [])
    for source in sources:
        paths = (source,) if isinstance(source, Path) else source
        for path in paths:
            resolved = path.resolve()
            if resolved not in bucket:
                bucket.append(resolved)


def _require_dict(value: object, label: str) -> dict:
    if not isinstance(value, dict):
        raise ContentManifestError(f"{label} is not a JSON object")
    return value


def expected_outputs(project: Path = DEFAULT_PROJECT) -> dict[Path, list[Path]]:
    """Map each generated Unreal asset to the source files that feed it."""
    project = project.resolve()
    source_assets = project / "SourceAssets"
    data_dir = source_assets / "Data"
    content = project / CONTENT_ROOT

    data_files = sorted(data_dir.glob("*.json"))
    if not data_files:
        raise ContentManifestError(f"no build inputs under {data_dir}")

    outputs: dict[Path, list[Path]] = {}

    # The map depends on every data manifest: layout, water, materials, cast,
    # assets and the character definition all feed the level build.
    _add(outputs, project / MAP_REL, data_files)
    # So do the tables that swap its scatter meshes for the Fab packs' at that moment; they live in code.
    swap = [project.parent / "Tools" / "dai" / f"{name}.py" for name in ("fab_swap", "fab_nature", "fab_props")]
    swap.append(project / "Content" / "Python" / "duel_academy" / "fab_materials.py")
    _add(outputs, project / MAP_REL, [path for path in swap if path.is_file()])
    # The material collection is only written by a full content build and never reads the dressing overlay;
    # listing it would make every level-only rebuild leave the collection "stale".
    _add(outputs, project / MPC_REL, [path for path in data_files if path.name != "dressing.json"])

    # Static meshes: SourceAssets/Data/assets.json -> /Game/DuelAcademy/Meshes/<folder>/<name>
    assets = _load_json(data_dir / "assets.json")
    if not isinstance(assets, list):
        raise ContentManifestError("assets.json is not a JSON list")
    for index, entry in enumerate(assets):
        if not isinstance(entry, dict):
            raise ContentManifestError(f"assets.json[{index}] is not an object")
        name, folder, relative = entry.get("name"), entry.get("folder"), entry.get("file")
        if not name or not folder or not relative:
            raise ContentManifestError(f"assets.json[{index}] needs name, folder and file")
        _add(
            outputs,
            content / "Meshes" / str(folder) / f"{name}.uasset",
            _source_path(project, str(relative), f"assets.json[{index}]"),
            data_dir / "assets.json",
        )

    # Anime cast: meshes, takes and duel disks.
    cast = _require_dict(_load_json(data_dir / "cast.json"), "cast.json")
    meshes = _require_dict(cast.get("meshes"), "cast.json.meshes")
    for key, mesh in meshes.items():
        mesh = _require_dict(mesh, f"cast.json.meshes.{key}")
        name, relative = mesh.get("name"), mesh.get("file")
        if not name or not relative:
            raise ContentManifestError(f"cast.json.meshes.{key} needs name and file")
        _add(
            outputs,
            content / "Characters" / f"{name}.uasset",
            _source_path(project, str(relative), f"cast.json.meshes.{key}"),
            data_dir / "cast.json",
        )
    groups = _require_dict(cast.get("groups"), "cast.json.groups")
    for group_key, group in groups.items():
        group = _require_dict(group, f"cast.json.groups.{group_key}")
        disk = group.get("duel_disk")
        if isinstance(disk, dict) and disk.get("name") and disk.get("file"):
            _add(
                outputs,
                content / "Characters" / f"{disk['name']}.uasset",
                _source_path(project, str(disk["file"]), f"cast.json.groups.{group_key}.duel_disk"),
                data_dir / "cast.json",
            )
        anims = _require_dict(group.get("anims") or {}, f"cast.json.groups.{group_key}.anims")
        for state, anim in anims.items():
            anim = _require_dict(anim, f"cast.json.groups.{group_key}.anims.{state}")
            name, relative = anim.get("name"), anim.get("file")
            if not name or not relative:
                raise ContentManifestError(f"cast.json.groups.{group_key}.anims.{state} needs name and file")
            _add(
                outputs,
                content / "Characters" / f"{name}.uasset",
                _source_path(project, str(relative), f"cast.json.groups.{group_key}.anims.{state}"),
                data_dir / "cast.json",
            )

    # The procedural student (fallback avatar).
    character_path = data_dir / "character.json"
    if character_path.is_file():
        character = _require_dict(_load_json(character_path), "character.json")
        mesh = character.get("mesh")
        if mesh:
            _add(
                outputs,
                content / "Characters" / "SK_Student.uasset",
                _source_path(project, str(mesh), "character.json.mesh"),
                character_path,
            )
        anims = character.get("anims") or {}
        if isinstance(anims, dict):
            for state, relative in anims.items():
                if not relative:
                    continue
                _add(
                    outputs,
                    content / "Characters" / f"A_Student_{state}.uasset",
                    _source_path(project, str(relative), f"character.json.anims.{state}"),
                    character_path,
                )

    # Textures are imported recursively, keeping their sub-folders.
    texture_root = source_assets / "Textures"
    for path in sorted(texture_root.rglob("*")):
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            relative = path.relative_to(texture_root)
            _add(outputs, content / "Textures" / relative.with_suffix(".uasset"), path)

    # Audio is imported from the top level only.
    for path in sorted((source_assets / "Audio").glob("*.wav")):
        _add(outputs, content / "Audio" / f"{path.stem}.uasset", path)

    if not outputs:
        raise ContentManifestError("no generated assets could be derived from SourceAssets")
    return outputs


def check_content(project: Path = DEFAULT_PROJECT) -> list[Issue]:
    """Return every missing/stale generated asset.  An empty list means fresh."""
    project = project.resolve()
    outputs = expected_outputs(project)
    mtimes: dict[Path, float] = {}

    def mtime(path: Path) -> float:
        if path not in mtimes:
            mtimes[path] = path.stat().st_mtime
        return mtimes[path]

    issues: list[Issue] = []
    for output, sources in sorted(outputs.items(), key=lambda item: str(item[0]).lower()):
        if not output.is_file():
            issues.append(Issue(output, "missing generated asset"))
            continue
        missing = [source for source in sources if not source.is_file()]
        if missing:
            issues.append(Issue(output, f"missing source {_display(project, missing[0])}"))
            continue
        if not sources:
            continue
        newest = max(sources, key=mtime)
        if mtime(output) + TOLERANCE_SECONDS < mtime(newest):
            issues.append(Issue(output, f"older than source {_display(project, newest)}"))
    return issues


def _display(project: Path, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(project))
    except ValueError:
        return str(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check that DuelAcademyIsland/Content/DuelAcademy was rebuilt from the current SourceAssets.",
    )
    parser.add_argument("--project", type=Path, default=DEFAULT_PROJECT,
                        help=f"Unreal project directory (default: {DEFAULT_PROJECT})")
    parser.add_argument("--json", action="store_true", help="print the issues as JSON")
    parser.add_argument("--max-examples", type=int, default=12,
                        help="how many stale assets to print (default: 12)")
    args = parser.parse_args(argv)

    try:
        issues = check_content(args.project)
    except ContentManifestError as exc:
        print(f"content freshness: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps([{"output": str(issue.output), "reason": issue.reason} for issue in issues], indent=2))
    elif not issues:
        print(f"Content is fresh: {len(expected_outputs(args.project))} generated assets checked.")
    else:
        print(f"Content is STALE: {len(issues)} generated asset(s) need a build:")
        for issue in issues[: max(0, args.max_examples)]:
            print(f"  {_display(args.project.resolve(), issue.output)}: {issue.reason}")
        remaining = len(issues) - max(0, args.max_examples)
        if remaining > 0:
            print(f"  ... and {remaining} more")
        print("Run the content build before packaging:")
        print("  python Tools/package_win64.py --content-only")

    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
