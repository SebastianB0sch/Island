"""The shared half of the Fab swap layers :mod:`dai.fab_nature` and :mod:`dai.fab_props`.

Both modules are tables: ``ASSETS`` (what the installed meshes measure) and ``REPLACE`` (which native scatter
group becomes which of them).  This module turns a table and the native instance groups into Fab instance
groups.  Pure Python, no Unreal or Blender.

* Every mesh is looked up on its own.  A pack that is not installed takes its variants out of the draw, and a
  native group none of whose variants is installed stays native.
* A Fab mesh that serves two native groups with different flags gets one output group per set of flags: one
  actor draws a whole group, so pebbles and boulders cannot share a collision and a cull distance.
* The variant is drawn from the plant's position.  Dealing them in turn followed the order of the layout, which
  is a grid, and showed as stripes; it also re-dealt every later plant when one was added.
"""

from __future__ import annotations

import hashlib
import math
import os
from typing import NamedTuple

CONTENT = "DuelAcademyIsland/Content"
COAST_Z = 600.0                 # cm: below this the ground is beach and foreshore
BANK_REACH = 250.0              # cm from the water's edge that still counts as its bank
BANK_RISE = 90.0                # cm the ground may lie above the water there


class Use(NamedTuple):
    """One Fab mesh in the draw for a native group."""
    mesh: str
    weight: float = 1.0
    size: float = 1.0           # times the group's target height: species differ in height
    where: str = ""             # "" anywhere, "coast", "inland" or "bank"
    under: str = ""             # a second mesh planted in the same spot (leaves for flowers without any)
    under_height: float = 0.0   # its height in metres at native scale 1


def repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def asset_file(path: str, root: str) -> str:
    """The .uasset behind an object path like /Game/Pack/Folder/SM_X.SM_X."""
    package = path.rsplit(".", 1)[0]
    return os.path.join(root, *CONTENT.split("/"), *package.removeprefix("/Game/").split("/")) + ".uasset"


def installed(assets: dict, root: str | None = None) -> frozenset:
    """The names in ``assets`` whose mesh is on this machine."""
    root = root or repo_root()
    return frozenset(name for name, a in assets.items() if os.path.isfile(asset_file(a["path"], root)))


def native_name(key: str, group: dict) -> str:
    """The native mesh a group draws: hand-dressed groups have keys like SM_Fern_A__harbour and say it in ``mesh``."""
    return group.get("mesh") or key


def _draw(native: str, x: float, y: float) -> float:
    """0..1 from a position, unrelated for neighbours (a cheap checksum of grid positions still makes rows)."""
    digest = hashlib.blake2b(f"{native}:{x:.0f}:{y:.0f}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") / 2.0 ** 64


class Banks:
    """Where the ground is the bank of a river (water.json) or of the lake (config.py)."""
    CELL = 1000.0

    def __init__(self, rivers=(), lake=None):
        self.lake = lake        # (centre x, centre y, radius x, radius y, rotation in degrees, level), cm, Y up north
        self.cells: dict[tuple, list] = {}
        for river in rivers:
            for x, y, z, half in river["points"]:
                self.cells.setdefault((int(x // self.CELL), int(y // self.CELL)), []).append((x, y, z, half))
        self.reach = 1 + int((max((p[3] for c in self.cells.values() for p in c), default=0.0) + BANK_REACH) // self.CELL)

    @classmethod
    def load(cls, root: str | None = None) -> "Banks":
        """The island's own water; no banks at all if its data cannot be read."""
        import json
        path = os.path.join(root or repo_root(), "DuelAcademyIsland", "SourceAssets", "Data", "water.json")
        try:
            from . import config
            with open(path, encoding="utf-8") as fp:
                water = json.load(fp)
            rivers = water["rivers"] + water.get("inlets", [])
            lake = (config.LAKE_CENTER[0] * 100.0, config.LAKE_CENTER[1] * 100.0, config.LAKE_RADII[0] * 100.0,
                    config.LAKE_RADII[1] * 100.0, config.LAKE_ROT, config.LAKE_LEVEL * 100.0)
            return cls(rivers, lake)
        except (OSError, ValueError, KeyError, ImportError, AttributeError):
            return cls()

    def __contains__(self, item) -> bool:
        x, y, z = item[:3]
        if self.lake:
            cx, cy, rx, ry, rot, level = self.lake
            a = math.radians(rot)
            dx, dy = x - cx, -y - cy                    # the layout's Y points south
            q = math.hypot((dx * math.cos(a) + dy * math.sin(a)) / rx, (-dx * math.sin(a) + dy * math.cos(a)) / ry)
            # the shoreline wanders by a few per cent of the radius; the height tells the bank from the bed
            if 0.9 < q < 1.12 and 0.0 <= z - level < BANK_RISE:
                return True
        near, best = None, math.inf
        gx, gy = int(x // self.CELL), int(y // self.CELL)
        for i in range(gx - self.reach, gx + self.reach + 1):
            for j in range(gy - self.reach, gy + self.reach + 1):
                for p in self.cells.get((i, j), ()):
                    d = math.hypot(p[0] - x, p[1] - y)
                    if d < best:
                        near, best = p, d
        return near is not None and best - near[3] < BANK_REACH and 0.0 <= z - near[2] < BANK_RISE


def _fits(use: Use, item, banks) -> bool:
    if use.where == "coast":
        return item[2] < COAST_Z
    if use.where == "inland":
        return item[2] >= COAST_Z
    if use.where == "bank":
        return item in banks
    return True


def choose(native: str, uses, item, banks=()) -> Use:
    """The variant for one plant or stone: always the same one for the same spot."""
    fitting = [u for u in uses if _fits(u, item, banks)] or list(uses)
    at = _draw(native, item[0], item[1]) * sum(u.weight for u in fitting)
    for use in fitting:
        at -= use.weight
        if at < 0.0:
            return use
    return fitting[-1]


def _place(item, scale: float, z: float) -> list:
    return [item[0], item[1], round(z, 1), item[3], round(scale, 3)] + list(item[5:7])


def translate(groups: dict, assets: dict, replace: dict, categories: dict, have=None, banks=None) -> tuple[dict, dict]:
    """Translate native instance groups into Fab instance groups.

    ``groups`` is the layout's map: key -> {items: [[x_cm, y_cm, z_cm, yaw_ue, scale(, pitch, roll)], ...], flags}.
    ``have`` holds the installed asset names (None: all of them).  Returns (Fab key -> group, native key -> stats);
    a key missing from the stats was not translated and has to keep its native mesh.
    """
    out: dict[str, dict] = {}
    by_flags: dict[tuple, dict] = {}
    stats: dict[str, dict] = {}
    if banks is None:
        banks = Banks()

    def output(name: str, key: str, group: dict, spec: dict) -> dict:
        meta = categories[spec["category"]]
        flags = (bool(group.get("collision", meta["collision"])),
                 tuple(int(v) for v in group.get("cull", meta["cull"])),
                 bool(group.get("shadow", meta["shadow"])), spec.get("look", ""))
        found = by_flags.get((name,) + flags)
        if found is None:
            out_key = name if name not in out else f"{name}__{key.removeprefix('SM_')}"
            found = dict(mesh=assets[name]["path"], folder=group.get("folder") or meta["folder"],
                         label=f"Scatter_{out_key.removeprefix('SM_')}", collision=flags[0], cull=list(flags[1]),
                         shadow=flags[2], items=[])
            if flags[3]:
                found["look"] = flags[3]
            if assets[name].get("rot"):
                found["rot"] = [float(v) for v in assets[name]["rot"]]
            by_flags[(name,) + flags] = out[out_key] = found
        return found

    for key, group in sorted(groups.items()):
        native = native_name(key, group)
        spec = replace.get(native)
        items = group.get("items") or []
        if spec is None or not items:
            continue
        uses = [u for u in spec["variants"] if have is None or u.mesh in have]
        # a variant that only suits the beach or a bank does not carry a whole group on its own
        if not any(not u.where for u in uses):
            continue
        counts: dict[str, int] = {}
        for item in items:
            use = choose(native, uses, item, banks)
            asset, size = assets[use.mesh], float(item[4])
            scale = float(spec["target"]) * use.size * size / asset["height"]
            z = float(item[2]) - (asset["ground"] * scale + spec.get("sink", 0.0) * size) * 100.0
            output(use.mesh, key, group, spec)["items"].append(_place(item, scale, z))
            counts[use.mesh] = counts.get(use.mesh, 0) + 1
            if use.under and (have is None or use.under in have):
                low = assets[use.under]
                scale = use.under_height * size / low["height"]
                output(use.under, key, group, spec)["items"].append(
                    _place(item, scale, float(item[2]) - low["ground"] * scale * 100.0))
        stats[key] = dict(target=spec["target"], count=len(items), variants=counts)
    return out, stats
