"""The game's own C++ for the world, compiled outside Unreal and run on the real island.

    game = gamehost.Game(island.load(), kinds=("DADoor",))     # spawns these actors of the level, with their properties
    player = game.player((0, -5800, 3600), yaw=90)             # ADAStudentCharacter with controller and camera
    game.tick(1 / 60, 30)
    game.get(door, "location", "alpha")

The sources of DuelAcademyIsland/Source are compiled unmodified against Tools/tests/world/WorldShim.h; what Unreal's header
tool would write (*.generated.h: Super, StaticClass, properties by name) is written here. Traces, sweeps and overlaps are
answered by kernel.cpp with the island's geometry. Every object file is kept by the content of all it reads, so a change of
one source compiles one source.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import ctypes
import functools
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402
import kernel  # noqa: E402
import reflect  # noqa: E402
from kernel import cxx  # noqa: E402

MODULE = reflect.PUBLIC.parent
CONTENT = engine.PROJECT / "Content"
SHIM = HERE.parent / "tests" / "world"
DUEL = HERE.parent / "tests" / "duel" / "ue"
# the game's sources in the library; what else they name is a stand-in of SHIM / "stubs" or defined in host.cpp
SOURCES = ("DAWorldActors", "DALifeActors", "DAInteriorPortal", "DANpcDirector", "DANpcSpawnPoint", "DAStudentNPC", "DAIslandManager",
           "DALocationVolume", "DAInteractable", "DAIslandSubsystem", "DAMusicSubsystem", "DACalendarSubsystem", "DASceneAnchor",
           "DAStudentCharacter", "DASaveGame", "DASettings", "DAProfileSubsystem", "DAPortalTest", "DANpcScheduleTest",
           "DAStorySubsystem", "DAEventGraph", "DAInventorySubsystem", "DADeckLogic", "DAOpponentSubsystem", "DATitleSystem", "DAShopSubsystem", "DACardRecords", "DAEconomyTests",
           "DAStorySelfTest", "DAStoryPlaythroughTest", "DAProfileSelfTest", "DAA02GateTests")


# --------------------------------------------------------------------------- what the header tool writes
_TYPES = r"float|double|bool|int32|uint8|FString|FName|FVector|FVector2D|FRotator|FLinearColor|E(?:DA)\w+|TArray<(?:FString|FVector|float|int32)>|" \
         r"TWeakObjectPtr<\w+>"


def _blank(text):
    """Without comments and strings, every other character where it was."""
    return re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"', lambda m: re.sub(r"[^\n]", " ", m.group()), text, flags=re.S)


def generated(name, text):
    """(X.generated.h, the function definitions) for one header."""
    code = re.sub(r"(?ms)^#if WITH_EDITORONLY_DATA.*?^#endif", lambda m: re.sub(r"[^\n]", " ", m.group()), _blank(text))
    line = [0]
    for part in code.split("\n"):
        line.append(line[-1] + len(part) + 1)

    def line_of(at):
        import bisect
        return bisect.bisect_right(line, at)
    file_id = "SHIM_" + re.sub(r"\W", "_", name)
    head = ["#undef CURRENT_FILE_ID", f"#define CURRENT_FILE_ID {file_id}"]
    out, classes = [], []
    # the outermost class or struct each GENERATED_BODY stands in, by reading on from its opening brace
    heads = list(re.finditer(r"\b(class|struct)\s+(?:\w+_API\s+)?(\w+)\s*(?:final\s*)?(?::\s*public\s+(\w+)([^{;]*))?\{", code))
    for m in heads:
        end = reflect._balanced(code, m.end() - 1)
        inner = [h for h in heads if m.end() <= h.start() < end]
        bodies = [b for b in re.finditer(r"\bGENERATED_BODY\s*\(\s*\)", code[:end]) if b.start() >= m.end()
                  and not any(h.start() < b.start() < reflect._balanced(code, h.end() - 1) for h in inner)]
        if not bodies:
            continue
        cls, base, macro = m.group(2), m.group(3), f"{file_id}_{line_of(bodies[0].start())}_GENERATED_BODY"
        if m.group(1) == "struct" or cls[0] == "I" or not base:
            head.append(f"#define {macro}")
            continue
        head.append(f"#define {macro} public: typedef {cls} ThisClass; typedef {base} Super; static UClass* StaticClass(); "
                    f"static void ShimProperties(UClass&); private:")
        classes.append(cls)
        body = list(text[m.end():end])
        plain = list(code[m.end():end])
        for h in inner:
            a, b = h.start() - m.end(), reflect._balanced(code, h.end() - 1) - m.end()
            plain[a:b] = [" "] * (b - a)
        body, plain = "".join(body), "".join(plain)
        rows, functions = {}, []
        for p in re.finditer(r"\bUPROPERTY\s*\(", plain):
            at = reflect._balanced(plain, p.end() - 1)
            d = re.match(r"\s*([^;=()]*?[\s>*&])(\w+)\s*(?:=[^;]*|\{[^;]*\})?;", plain[at:])
            if d:
                rows[d.group(2)] = d.group(1).strip()
        # plain members too, so that a check can look at a class's state
        for d in re.finditer(rf"(?m)^\t(?:mutable\s+)?({_TYPES})\s+(\w+)\s*(?:=[^;(]*)?;", plain):
            rows.setdefault(d.group(2), d.group(1))
        for f in re.finditer(r"\bUFUNCTION\s*\(\s*BlueprintNativeEvent", plain):
            at = reflect._balanced(plain, plain.index("(", f.start()))
            d = re.match(r"\s*([\w<>*&:\s]+?)\s*\b(\w+)\s*\(([^)]*)\)\s*(const)?\s*;", plain[at:])
            names = [re.search(r"(\w+)\s*$", a).group(1) for a in d.group(3).split(",") if a.strip()]
            functions.append(f"{d.group(1)} {cls}::{d.group(2)}({d.group(3)}) {d.group(4) or ''} "
                             f"{{ return {d.group(2)}_Implementation({', '.join(names)}); }}")
        out.append(f'UClass* {cls}::StaticClass() {{ static UClass* C = [] {{ UClass* N = ShimClassOf<{cls}>("{cls}", {base}::StaticClass()); '
                   f"ShimProperties(*N); return N; }}(); return C; }}")
        usable = {n: t for n, t in rows.items() if not re.search(r"Delegate|Signature|TMap|TSet|\*|TSharedPtr|EngineSynth", t)}
        out.append(f"void {cls}::ShimProperties(UClass& C) {{ " + " ".join(
            f'C.Property("{reflect.snake(n)}", &{cls}::{n});' for n in usable) + " }")
        out += functions
    enums = []
    for m in re.finditer(r"\benum\s+class\s+(E\w+)[^{;]*\{", code):
        body = re.sub(r"UMETA\s*\((?:[^()]|\([^)]*\))*\)", "", code[m.end():code.index("}", m.end())])
        if any(h.end() < m.start() < reflect._balanced(code, h.end() - 1) for h in heads):
            continue                                       # (inside a class)
        names = re.findall(r"^\s*(\w+)", body.replace(",", "\n"), re.M)
        e = m.group(1)
        enums.append(f"inline const std::vector<std::pair<std::string, int>>& ShimEnum({e}) {{ static const std::vector<std::pair<std::string, int>> V = {{ "
                     + ", ".join(f'{{ "{reflect.snake(n).upper()}", (int){e}::{n} }}' for n in names) + " }; return V; }")
    return "\n".join(head) + "\n", out, enums, classes


# what the duel shim's containers lack for the world's sources: put into the copy that is compiled here
_DUEL = {
    "	std::fprintf(stderr, \"FATAL %s at %s:%d\\n\", What, File, Line);\n	std::abort();\n":
    "	throw std::string(\"FATAL \") + What + \" at \" + File + \":\" + std::to_string(Line);\n",
    "	void Append(std::initializer_list<T> L)": "	void Append(const T* P, int32 N) { V.insert(V.end(), P, P + N); }\n"
    "	void AddUninitialized(int32 N) { V.resize(V.size() + N); }\n	void Append(std::initializer_list<T> L)",
    "template <class T> class TSharedPtr\n": "template <class T, int = 0> class TSharedPtr\n",
    "	void SetNum(int32 N, bool = true)": "	void SetNum(int32 N, EAllowShrinking) { SetNum(N); }\n	void SetNum(int32 N, bool = true)",
    "return *X; else return (X);": "return *X; else if constexpr (requires { typename std::remove_cvref_t<P>::ShimPointer; }) return *X; else return (X);",
    "	void AppendChar(TCHAR C)": "	int32 ReplaceInline(const TCHAR* A, const TCHAR* B) { *this = Replace(A, B); return 1; }\n"
    "	bool FindLastChar(TCHAR C, int32& Out) const { const size_t I = S.rfind(C); Out = I == std::string::npos ? INDEX_NONE : (int32)I; return Out != INDEX_NONE; }\n"
    "	const FString& ToString() const { return *this; }\n	void AppendChar(TCHAR C)",
}


@functools.lru_cache(maxsize=1)
def closure():
    """{file name: text} of all that is compiled, and for each .cpp the files it reaches."""
    texts = {p.name: p.read_text(encoding="utf-8") for p in [*SHIM.glob("*.h"), *SHIM.glob("*.cpp"), *(SHIM / "stubs").glob("*.h"),
                                                             DUEL / "UnrealShim.h", DUEL / "UnrealShim.cpp"]}
    lines = {n: str(p) for n in texts for p in (SHIM / n, SHIM / "stubs" / n, DUEL / n) if p.exists()}
    for old, new in _DUEL.items():
        if texts["UnrealShim.h"].count(old) != 1:
            raise RuntimeError(f"Tools/tests/duel/ue/UnrealShim.h changed: {old!r} is not there once")
        texts["UnrealShim.h"] = texts["UnrealShim.h"].replace(old, new)
    definitions, classes, seen = {}, [], {}
    queue = [f"{s}.cpp" for s in SOURCES] + ["host.cpp", "WorldShim.cpp", "UnrealShim.cpp"]
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        if name not in texts:
            path = next((p for p in (MODULE / "Private" / name, MODULE / "Public" / name) if p.is_file()), None)
            texts[name] = path.read_text(encoding="utf-8-sig") if path else '#pragma once\n#include "WorldShim.h"\n'
            if path:
                lines[name] = str(path)
        if (own := f"{Path(name).stem}.generated.h") and name.endswith(".h") and f'"{own}"' in texts[name]:
            head, body, enums, found = generated(name, texts[name])
            # the enums' tables come after the types: read by the file with the definitions only
            texts[own] = head
            definitions[name] = (body, enums)
            classes += found
        seen[name] = re.findall(r'^\s*#include\s+"([^"]+)"', texts[name], re.M)
        queue += seen[name]
    order = sorted(definitions)
    texts["Generated.cpp"] = "\n".join(
        [*(f'#include "{n}"' for n in order), *(e for n in order for e in definitions[n][1]),
         *(d for n in order for d in definitions[n][0]),
         "void ShimRegister() {", *(f"\t{c}::StaticClass();" for c in sorted(classes)), "}"]) + "\n"
    seen["Generated.cpp"] = order
    reach = {}
    for unit in (n for n in seen if n.endswith(".cpp")):
        reach[unit], queue = {unit}, [unit]
        while queue:
            fresh = set(seen[queue.pop()]) - reach[unit]
            reach[unit] |= fresh
            queue += fresh
    for name, path in lines.items():
        texts[name] = f'#line 1 "{path}"\n{texts[name]}'
    return texts, reach


@contextlib.contextmanager
def _alone(store, name):
    """One process builds, the others wait for it."""
    lock = store / f"{name}.lock"
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > 600:      # of a run that was killed
                    lock.unlink()
            time.sleep(0.2)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def build(jobs=None):
    """The library with the game in it."""
    compiler = cxx.compiler()
    if compiler is None:
        raise RuntimeError(cxx.NO_COMPILER)
    texts, reach = closure()
    store = cxx.cache_dir("world") or Path(tempfile.mkdtemp(prefix="dai-world-"))
    # (every member is open to the checks: `private` would hide a class's state from the property tables)
    flags = ["-std=c++20", "-O1", "-w", "-fPIC", "-Werror=return-type", "-Werror=format", "-fno-access-control"]
    reach["UnrealShim.cpp"].add("DuelNames.h")
    about = [cxx.toolchain(compiler), *flags]
    hashes = {n: cxx.digest(t) for n, t in texts.items()}
    objects = {u: store / f"{Path(u).stem}-{cxx.digest(*about, *(f'{n}:{hashes[n]}' for n in sorted(r)))[:24]}.o" for u, r in reach.items()}
    lib = store / f"game-{cxx.digest(*about, *(o.name for o in objects.values()))[:24]}{'.dll' if os.name == 'nt' else '.so'}"
    if lib.exists():
        os.utime(lib)
        return lib
    if compiler == "cl":
        raise RuntimeError("the world host needs clang++ or g++ on PATH")
    with _alone(store, lib.stem), tempfile.TemporaryDirectory() as tmp:
        if lib.exists():
            return lib
        for name, text in texts.items():
            path = Path(tmp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

        missing = [u for u in objects if not objects[u].exists()]
        shim = []
        if len(missing) > 3:                               # the shim read once for all of them
            subprocess.run([compiler, *flags, "-x", "c++-header", str(Path(tmp) / "WorldShim.h"), "-o", str(Path(tmp) / "WorldShim.h.gch")],
                           check=True, capture_output=True)
            shim = ["-include", str(Path(tmp) / "WorldShim.h")]

        def compile_unit(unit):
            if objects[unit].exists():
                os.utime(objects[unit])
                return ""
            run = None

            def write(target):
                nonlocal run
                first = ["-include", str(Path(tmp) / "DuelNames.h")] if unit == "UnrealShim.cpp" else shim
                run = subprocess.run([compiler, *flags, *first, "-I", tmp, "-c", str(Path(tmp) / unit), "-o", target], capture_output=True, text=True)
                if run.returncode:
                    raise RuntimeError(run.stderr)
            try:
                cxx.publish(objects[unit], write)
            except RuntimeError as e:
                return f"--- {unit}\n{e}"
            return ""
        with concurrent.futures.ThreadPoolExecutor(jobs or min(2, os.cpu_count() or 2)) as pool:
            errors = [e for e in pool.map(compile_unit, sorted(objects, key=lambda u: -len(texts[u]))) if e]
        if errors:
            raise RuntimeError("\n".join(errors))

        def link(target):
            run = subprocess.run([compiler, "-shared", "-Wl,-z,defs", *map(str, objects.values()), "-o", target], capture_output=True, text=True)
            if run.returncode:
                raise RuntimeError(run.stderr)
        cxx.publish(lib, link)
    for old in sorted(store.glob("*.*"), key=lambda p: p.stat().st_mtime, reverse=True)[4 * len(objects) + 8:]:
        old.unlink(missing_ok=True)
    return lib


# --------------------------------------------------------------------------- the game from Python
@functools.lru_cache(maxsize=1)
def library():
    lib = ctypes.CDLL(str(build()))
    lib.game_geometry.argtypes = [ctypes.c_void_p] * 3
    lib.game_call.argtypes, lib.game_call.restype = [ctypes.c_char_p], ctypes.c_char_p
    return lib


@functools.lru_cache(maxsize=1)
def sounds():
    """{asset name: seconds} of every sound the importer brings in."""
    out = {}
    for path in (engine.PROJECT / "SourceAssets").rglob("*.wav"):
        with contextlib.suppress(wave.Error, EOFError), wave.open(str(path)) as w:
            out[path.stem] = w.getnframes() / w.getframerate()
    return out


def _value(v):
    """A property of the level as JSON; None for what the host has no use for."""
    if isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (list, tuple)):
        out = [_value(x) for x in v]
        return None if None in out else out
    if isinstance(v, engine.Vector):
        return [v.x, v.y, v.z]
    if isinstance(v, engine._Kind):
        return v.kind
    if isinstance(v, engine.Actor):
        return "@" + _name(v)
    if hasattr(v, "r") and hasattr(v, "g"):
        return [v.r, v.g, v.b, getattr(v, "a", 1.0)]
    if hasattr(v, "pitch"):
        return [v.pitch, v.yaw, v.roll]
    if hasattr(v, "x") and hasattr(v, "y") and not hasattr(v, "z"):
        return [v.x, v.y]
    return getattr(v, "name", None)


def _name(actor):
    """Unlike the engine's stand-in, every actor has a name of its own here."""
    return f"{actor.kind}_{id(actor):x}"


class HostError(AssertionError):
    pass


class Game:
    """A world of its own with the level's actors of some kinds in it. One at a time: a new one ends the last."""

    PLACED = ("DAIslandManager", "DALocationVolume", "DAInteractable", "DADoor", "DAInteriorPortal", "DANpcDirector", "DANpcSpawnPoint", "DAStudentNPC", "DASceneAnchor",
              "DAFloatingActor", "DASpinner", "DAFountain", "DAAmbientSound", "DALighthouseBeam", "DABirdFlock", "DirectionalLight", "PointLight", "SpotLight", "SkyLight",
              "ExponentialHeightFog", "SkyAtmosphere", "PlayerStart")

    def __init__(self, isle, kinds=PLACED, scene=None, flags="", seed=1, begin=True, edit=None, cards=False):
        """edit(kind, actor, row) may change a row before it is spawned, or return False to leave the actor out."""
        self.isle, self.lib = isle, library()
        self.look(scene or isle.scene)
        self.id, self.actor = {}, {}
        self.call("assets", content=str(CONTENT) + "/", sounds=sounds(),
                  meshes={n: [*map(float, isle.meshes.bounds(n)[0]), *map(float, isle.meshes.bounds(n)[1])] for n in self._meshes(kinds)})
        self.call("world", flags=flags, seed=seed, cards=cards)
        rows = []
        for a in isle.actors:
            if a.kind in kinds:
                row = self.row(a)
                if edit is None or edit(a.kind, a, row) is not False:
                    rows.append((a, row))
        here = {"@" + r["name"] for _, r in rows}
        for _, r in rows:                                  # (what it names must be in this world)
            r["props"] = {k: v for k, v in r["props"].items() if not (isinstance(v, str) and v[:1] == "@" and v not in here)}
        rows.sort(key=lambda r: any(isinstance(v, str) and v[:1] == "@" for v in r[1]["props"].values()))      # (after those they name)
        for (a, _), number in zip(rows, self.calls(r for _, r in rows)):
            self.id[id(a)] = number
            self.actor[number] = a
        for a, _ in rows:
            if a.kind == "DAIslandManager":
                self.manager = self.id[id(a)]
                for name, args in self._water(a):
                    self.call("manager", id=self.manager, call=name, **args)
        if begin:
            self.call("begin")

    def _meshes(self, kinds):
        """The meshes whose size the game asks for."""
        names = {getattr(a.props.get("leaf_mesh"), "name", None) for a in self.isle.actors if a.kind in kinds} | {self._mesh(a) for a in self.isle.actors if a.kind in kinds}
        return {n for n in names if n and n in self.isle.meshes.info}

    @staticmethod
    def _mesh(a):
        return next((p.calls["set_static_mesh"][0].name for p in a.parts.values() if p.calls.get("set_static_mesh")), None)

    @staticmethod
    def _water(manager):
        """The importer's calls that hand the manager its waves, mask and rivers, in order."""
        yield "clear_water_data", {}
        for lake, numbers in manager.calls["set_wave_set"]:
            yield "set_wave_set", {"lake": lake, "numbers": numbers}
        for data, size, lo, hi in manager.calls["set_wave_mask_base64"]:
            yield "set_wave_mask_base64", {"data": data, "size": size, "min": [lo.x, lo.y, 0], "max": [hi.x, hi.y, 0]}
        for name, numbers in manager.calls["add_river"]:
            yield "add_river", {"name": name, "numbers": numbers}
        yield "refresh_water_caches", {}

    def row(self, a):
        r = a.rotation
        row = {"do": "spawn", "kind": a.kind, "name": _name(a), "location": [a.location.x, a.location.y, a.location.z], "rotation": [r.pitch, r.yaw, r.roll],
               "scale": [a.scale.x, a.scale.y, a.scale.z], "hidden": bool(a.hidden), "tags": [str(t) for t in a.props.get("tags", [])]}
        known = reflect.properties(a.kind) if a.kind.startswith("DA") else {}
        row["props"] = {k: v for k, x in a.props.items() if k in known and (v := _value(x)) is not None}
        if mesh := self._mesh(a):
            row["mesh"] = mesh
        for part in a.parts.values():
            if "set_visibility" in part.calls:
                row["visible"] = bool(part.calls["set_visibility"][0])
            if "set_intensity" in part.calls or "intensity" in part.props:
                row["intensity"] = float(part.calls["set_intensity"][0] if "set_intensity" in part.calls else part.props["intensity"])
        return row

    def look(self, scene):
        """From now on, traces meet this geometry."""
        self.scene = scene
        k = kernel.library()
        self.lib.game_geometry(scene._handle, ctypes.cast(k.wk_rays, ctypes.c_void_p), ctypes.cast(k.wk_closest, ctypes.c_void_p))

    def calls(self, rows):
        rows = list(rows)
        out = json.loads(self.lib.game_call(json.dumps(rows).encode()).decode("utf-8", "replace"))
        if out and isinstance(out[-1], dict) and "error" in out[-1]:
            raise HostError(f"{rows[len(out) - 1]['do']}: {out[-1]['error']}")
        return out

    def call(self, do, **args):
        return self.calls([{"do": do, **args}])[0]

    # shorthands
    def number(self, a):
        return a if isinstance(a, int) else self.id[id(a)]

    def player(self, feet, yaw=0.0):
        """The student, standing with the feet there."""
        half = 92.0                                        # (more or less: the player settles on the floor)
        made = self.call("player", location=[feet[0], feet[1], feet[2] + half + 3.0], yaw=yaw)
        self.me, self.hud = made["player"], made["hud"]
        return self.me

    def place(self, who, feet, yaw=0.0, pitch=0.0):
        half = self.get(who, "half_height")
        self.call("place", id=self.number(who), location=[feet[0], feet[1], feet[2] + half + 3.0], yaw=yaw, pitch=pitch)

    def tick(self, dt=1 / 60, count=1):
        return self.call("tick", dt=dt, count=count)

    def get(self, who, *names):
        out = self.call("read", id=self.number(who), names=names)
        return out if len(names) > 1 else out[0]

    def set(self, who, **props):
        self.call("write", id=self.number(who), props=props)
