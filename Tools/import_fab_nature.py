"""Install the licensed Fab nature / prop packs into the local UE project.

The packs are **not redistributable**.  This script copies the content the island uses from the
donor projects on this machine (see ``DONORS`` and ``PACKS``) into the same ``/Game`` folder here:
an Unreal asset refers to its materials and textures by that path, so a pack cannot be renamed.

The destinations are gitignored, and a destination git would track is refused.  Every pack is
optional: one that is not on this machine is skipped, and the level build uses the packs it finds
(a fresh checkout keeps the native procedural trees/grass and the curated CC0 props).

    python Tools/import_fab_nature.py --dry-run
    python Tools/import_fab_nature.py
    python Tools/import_fab_nature.py --donor main="D:/Fab/Content"
    python Tools/import_fab_nature.py --pack luxart --force

A pack is copied as a whole folder, or - when it lists ``meshes`` - as just those meshes and
everything they import (materials, textures), which keeps multi-gigabyte packs small.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(REPO, "DuelAcademyIsland", "Content")

# Content folders of the projects the packs were added to with the Fab / Epic launcher.
DONORS = {
    "main": r"C:\dev\argh\ue5\Content",
    "authority": r"C:\dev\absolute_authority\AbsoluteAuthority\Content",
}

# Copying must not fill the disk: Unreal's derived data for new meshes and textures needs room too.
SPARE_BYTES = 2 * 1024 ** 3


@dataclass(frozen=True)
class Pack:
    key: str
    label: str
    donor: str
    folder: str               # relative to Content, the same in the donor and here
    marker: str               # a file below ``folder`` that proves the pack is there
    meshes: tuple = ()        # package paths below ``folder``: copy only these and what they import


PACKS = (
    Pack("stylehex", "StyleHex FREE Stylized Forest Sample", "main", "StyleHex_Studio",
         "Free_Packs/FREE_Stylized_Forest_Sample/Meshes/Trees/SM_Tree_Birch_1.uasset"),
    Pack("pbr-foliage", "Stylized PBR Nature - Foliage", "main", "Stylized_PBR_Nature/Foliage",
         "Assets/SM_Common_Tree_01.uasset"),
    Pack("pbr-rocks", "Stylized PBR Nature - Rocks", "main", "Stylized_PBR_Nature/Rocks",
         "Assets/SM_R_Rock_01.uasset"),
    Pack("tropical", "Tropical Garden Lounge - Vegetation", "main", "TropicalGardenLounge/Vegetation",
         "StaticMeshes/SM_PlamTree.uasset"),
    Pack("tropical-shared", "Tropical Garden Lounge - Shared materials", "main", "TropicalGardenLounge/Misc",
         "Materials/M_BaseColor_Normal.uasset"),
    Pack("college", "College Raimon (Fab environment)", "main", "CollegeRaimon",
         "Meshes/SM_ao336_lv1.uasset"),
    Pack("luxart", "Stylized Vegetation Pack by LuxArt Studios", "authority",
         "Vegetation_Stylized_Pack_ByLuxArtStudios", "Mesh/Trees/S_Tree_A.uasset"),
)


# --------------------------------------------------------------------------- package imports
class _Reader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def i32(self) -> int:
        value = struct.unpack_from("<i", self.data, self.pos)[0]
        self.pos += 4
        return value

    def string(self) -> str:
        size = self.i32()
        start = self.pos
        if size >= 0:
            self.pos += size
            return self.data[start:self.pos - 1].decode("latin-1") if size else ""
        self.pos += -2 * size
        return self.data[start:self.pos - 2].decode("utf-16-le", "replace")


def package_imports(data: bytes) -> set[str]:
    """Packages that ``data`` (a .uasset) imports, read from its import table.

    A plain search for "/Game/" in the bytes is not enough: Unreal stores ``SM_Foo_1`` as the name
    ``SM_Foo`` plus a number, so the search would report a package that does not exist.
    """
    r = _Reader(data)
    if r.i32() & 0xFFFFFFFF != 0x9E2A83C1:
        raise ValueError("not an Unreal package")
    legacy = r.i32()
    r.i32()                                     # UE3 version
    ue4 = r.i32()
    ue5 = r.i32() if legacy <= -8 else 0
    r.i32()                                     # licensee version
    if legacy <= -9:                            # saved hash + header size moved in front of the custom versions
        r.pos += 20
        r.i32()
    custom = r.i32()
    r.pos += 20 * custom
    if legacy > -9:
        r.i32()
    r.string()                                  # package name / folder
    editor_only_stripped = bool(r.i32() & 0x80000000)
    name_count, name_offset = r.i32(), r.i32()
    if ue5 >= 1008:                             # soft object paths
        r.pos += 8
    if ue4 >= 516 and not editor_only_stripped:
        r.string()                              # localisation id
    r.pos += 16                                 # gatherable text, exports
    import_count, import_offset = r.i32(), r.i32()

    r.pos, names = name_offset, []
    for _ in range(name_count):
        names.append(r.string())
        r.pos += 4                              # name hashes

    def name() -> str:
        text, number = names[r.i32()], r.i32()
        return text if number == 0 else f"{text}_{number - 1}"

    r.pos, found = import_offset, set()
    for _ in range(import_count):
        name()                                  # class package
        cls = name()
        r.i32()                                 # outer
        obj = name()
        if ue4 >= 520 and not editor_only_stripped:
            name()                              # package name
        if ue5 >= 1003:
            r.i32()                             # optional
        if cls == "Package":
            found.add(obj)
    return found


def package_file(content: str, package: str) -> str:
    return os.path.join(content, *package.removeprefix("/Game/").split("/")) + ".uasset"


def closure(content: str, packages) -> tuple[list[str], list[str]]:
    """``packages`` and every /Game package they need: (found, missing), as package paths."""
    found, missing, todo = set(), set(), list(packages)
    while todo:
        package = todo.pop()
        if package in found or package in missing or not package.startswith("/Game/"):
            continue
        path = package_file(content, package)
        if not os.path.isfile(path):
            missing.add(package)
            continue
        found.add(package)
        with open(path, "rb") as fp:
            todo.extend(package_imports(fp.read()))
    return sorted(found), sorted(missing)


# --------------------------------------------------------------------------- copying
def pack_files(pack: Pack, content: str) -> list[str]:
    """Files of the pack in the donor's ``content``, relative to it. Raises when a dependency is missing."""
    if pack.meshes:
        found, missing = closure(content, [f"/Game/{pack.folder}/{m}" for m in pack.meshes])
        if missing:
            raise FileNotFoundError(f"{pack.label}: {len(missing)} packages missing, e.g. {missing[0]}")
        return [os.path.relpath(package_file(content, p), content) for p in found]
    base = os.path.join(content, *pack.folder.split("/"))
    return [os.path.relpath(os.path.join(folder, name), content)
            for folder, _dirs, names in os.walk(base) for name in names]


def git_would_track(path: str) -> bool:
    """True when ``path`` is not covered by .gitignore, so licensed files could be committed."""
    result = subprocess.run(["git", "-C", REPO, "check-ignore", "-q", path], capture_output=True, check=False)
    return result.returncode == 1


def install(pack: Pack, donors: dict, content: str = CONTENT, force: bool = False, dry_run: bool = False) -> str:
    """Install one pack: "installed", "present", "absent" or "refused"."""
    source = donors[pack.donor]
    marker = os.path.join(source, *pack.folder.split("/"), *pack.marker.split("/"))
    dest = os.path.join(content, *pack.folder.split("/"))
    if os.path.isfile(os.path.join(dest, *pack.marker.split("/"))) and not force:
        print(f"import_fab_nature: {pack.key}: already installed (use --force to replace)")
        return "present"
    if not os.path.isfile(marker):
        print(f"import_fab_nature: {pack.key}: not on this machine, skipped ({marker})")
        return "absent"
    if os.path.realpath(source) == os.path.realpath(content):   # --force would delete the only copy
        print(f"import_fab_nature: {pack.key}: the donor is this project itself", file=sys.stderr)
        return "refused"
    try:
        files = pack_files(pack, source)
    except (FileNotFoundError, ValueError) as exc:
        print(f"import_fab_nature: {pack.key}: {exc}", file=sys.stderr)
        return "refused"
    size = sum(os.path.getsize(os.path.join(source, f)) for f in files)
    print(f"import_fab_nature: {pack.key}: {len(files)} files, {size / 1024 ** 2:.0f} MB  {source} -> {dest}")
    if dry_run:
        return "absent"
    if git_would_track(os.path.join(dest, "SOURCE.txt")):
        print(f"import_fab_nature: {pack.key}: {dest} is not in .gitignore; add it first", file=sys.stderr)
        return "refused"
    os.makedirs(content, exist_ok=True)
    if shutil.disk_usage(content).free < size + SPARE_BYTES:
        print(f"import_fab_nature: {pack.key}: not enough free disk space", file=sys.stderr)
        return "refused"
    # the marker goes last: a copy that was cut short does not pass for an installed pack the next time
    files.sort(key=lambda f: os.path.normcase(os.path.join(source, f)) == os.path.normcase(marker))
    if force and os.path.isdir(dest):
        shutil.rmtree(dest)
    for rel in files:
        target = os.path.join(content, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(os.path.join(source, rel), target)
    with open(os.path.join(dest, "SOURCE.txt"), "w", encoding="utf-8", newline="\n") as fp:
        fp.write(f"{pack.label}\n"
                 "Licensed Fab marketplace content. Installed locally by Tools/import_fab_nature.py.\n"
                 "Do not redistribute. This folder is excluded by .gitignore.\n")
    return "installed"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--donor", action="append", default=[], metavar="NAME=CONTENT_FOLDER",
                        help="where a donor project's Content is: " +
                             ", ".join(f"{k}={v}" for k, v in DONORS.items()))
    parser.add_argument("--source", help="shorthand for --donor main=...")
    parser.add_argument("--pack", action="append", choices=[p.key for p in PACKS],
                        help="install only this pack (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="show files and sizes, copy nothing")
    parser.add_argument("--force", action="store_true", help="replace an existing install")
    args = parser.parse_args(argv)

    donors = dict(DONORS)
    if args.source:
        donors["main"] = args.source
    for entry in args.donor:
        name, sep, path = entry.partition("=")
        if not sep or name not in donors:
            parser.error(f"--donor {entry}: expected NAME=FOLDER with NAME one of {', '.join(donors)}")
        donors[name] = path
    donors = {name: os.path.abspath(path) for name, path in donors.items()}

    results = [install(p, donors, force=args.force, dry_run=args.dry_run)
               for p in PACKS if not args.pack or p.key in args.pack]
    if "installed" in results:
        print("import_fab_nature: installed. Restart the Unreal editor, then rebuild the level.")
        print("import_fab_nature: WARNING: licensed Fab content - do not commit or redistribute.")
    if "refused" in results:
        return 1
    if not args.dry_run and not {"installed", "present"} & set(results):
        print("import_fab_nature: no pack found; use --donor to say where they are", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
