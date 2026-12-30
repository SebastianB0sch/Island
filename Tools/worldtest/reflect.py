"""What the Unreal header tool would know about the module's classes: properties, enums and functions with the names the
editor's Python has for them, read from the headers of DuelAcademyIsland/Source.

The level builder sets C++ properties by name (`fade_out_seconds`), and a name that does not exist is only a warning in a
log of thousands of lines, with an actor that keeps its default. engine.py checks every name and value against these tables.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[2] / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland" / "Public"


def snake(name):
    """Unreal's Python spelling of a C++ name: bUseWaves -> use_waves, MapID -> map_id, CardShop -> card_shop."""
    if re.match(r"b[A-Z]", name):
        name = name[1:]
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name)
    return name.lower()


def _balanced(text, at):
    """The end of the bracket that opens at text[at]."""
    depth = 0
    for i in range(at, len(text)):
        if text[i] in "({":
            depth += 1
        elif text[i] in ")}":
            depth -= 1
            if depth == 0:
                return i + 1
    raise ValueError("unbalanced header")


def _strip(text):
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S)


def parse(text):
    """({class: {"base", "properties": {python name: (C++ type, default, specifiers)}, "functions": set}},
    {enum: [MEMBER, ...]}) of one header, class and enum names without their A / U / E prefix."""
    text = _strip(text)
    classes, enums = {}, {}
    for m in re.finditer(r"\bUENUM\s*\([^)]*\)\s*enum\s+class\s+E(\w+)[^{]*\{", text):
        body = text[m.end():_balanced(text, m.end() - 1) - 1]
        names = re.findall(r"^\s*(\w+)", re.sub(r"UMETA\s*\((?:[^()]|\([^)]*\))*\)", "", body).replace(",", "\n"), re.M)
        enums[m.group(1)] = [snake(n).upper() for n in names]
    for m in re.finditer(r"\bUCLASS\s*\(", text):
        head = re.compile(r"\s*class\s+(?:\w+_API\s+)?[AU](\w+)\s*(?:final\s*)?:\s*public\s+(\w+)[^{]*\{").match(
            text, _balanced(text, m.end() - 1))
        if not head:
            continue
        body = text[head.end():_balanced(text, head.end() - 1) - 1]
        info = {"base": head.group(2)[1:], "properties": {}, "functions": set()}
        for p in re.finditer(r"\bUPROPERTY\s*\(", body):
            end = _balanced(body, p.end() - 1)
            decl = re.match(r"\s*([^;=]*?[\s>*&])(\w+)\s*(?::\s*\d+)?(?:=\s*([^;]*)|\{([^;]*)\})?;", body[end:])
            if decl:
                info["properties"][snake(decl.group(2))] = (decl.group(1).strip(), decl.group(3) or decl.group(4),
                                                            body[p.end():end - 1])
        for p in re.finditer(r"\bUFUNCTION\s*\(", body):
            decl = re.match(r"\s*(?:virtual\s+|static\s+)*[^;({]*?(\w+)\s*\(", body[_balanced(body, p.end() - 1):])
            if decl:
                info["functions"].add(snake(decl.group(1)))
        classes[head.group(1)] = info
    return classes, enums


@functools.lru_cache(maxsize=None)
def module():
    """The tables of the whole module."""
    classes, enums = {}, {}
    for path in sorted(PUBLIC.glob("*.h")):
        c, e = parse(path.read_text(encoding="utf-8-sig"))
        classes.update(c)
        enums.update(e)
    return classes, enums


def properties(name):
    """All properties of a class, those of its bases in the module included."""
    classes, _ = module()
    out = {}
    while name in classes:
        out = {**classes[name]["properties"], **out}
        name = classes[name]["base"]
    return out
