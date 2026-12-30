# Testing without booting the game

```bash
python Tools/tests/run.py
```

runs everything that can be checked without Unreal: rules, data, story, water, animation and the 3D island itself. It
needs Python 3.12 or newer with `numpy` and `pillow`, and a C++ compiler (clang++ or g++; with Visual Studio alone the
duel engine and the island's gameplay suite are skipped, and say so). With `scipy` and Blender's `bpy` in the same Python the
clothing, terrain and pipeline checks run as well.

| Command | What for |
|---|---|
| `python Tools/tests/run.py world` | only the checks with a word in their name, here the 3D island |
| `python Tools/tests/run.py --list` | what there is, and how long it took last time |
| `python Tools/worldtest/changes.py` | **what did my change do to the island?** Compares with the last commit (or any git ref) and writes a page with before/after pictures of every place that changed |
| `python Tools/worldtest/render.py plaza --out out/` | a picture of a place, drawn from the exported meshes (`--show faults` marks holes, flicker and missing materials) |

Compiled programs and decoded meshes are kept in `Tools/.cache/tests` by content; whether a check passed is never kept.
`DAI_TEST_CACHE=off` does without.

## After changing the island

1. Export as usual (`Tools/build_island.py`), so that `SourceAssets` is up to date.
2. `python Tools/worldtest/changes.py`: look at the pictures. Is it what you meant, and nothing else?
3. `python Tools/tests/run.py world validate`.

## How the island is checked

`Tools/worldtest` runs the real level scripts (`Content/Python/duel_academy`) against a strict stand-in for the `unreal`
module that knows the C++ classes' properties from their headers, and puts the exported FBX meshes where the scripts spawn
them. The result, some 5,400 actors and 264,000 placed meshes, answers rays, distances and pictures in memory.

| Suite `Tools/tests/test_world_...` | Protects against |
|---|---|
| `engine` | level scripts that fail or warn, unknown properties and assets, ids that point nowhere |
| `assets` | broken meshes: holes, faces inside out, missing materials and textures, collision that does not fit, triangle counts that grow |
| `placement` | things floating, sunk, duplicated or inside each other, plants on roads, signs nobody can read, doors into walls, rivers out of their beds |
| `walk` | places one cannot stand, doors and stairs one cannot pass, holes to fall through, traps, invisible walls |
| `views` | what the player sees: missing faces, flicker, sky through walls, blocked story cameras, and unintended changes against small reference pictures |
| `gameplay` | the game's own C++ for doors, portals, students, timetable, story and boats, run on the island's geometry |
| `budget` | triangles, draw calls and lights per view that grow |
| `changes`, `kernel` | the tools themselves |

`Tools/world/check_reachability.py`, part of the full run, proves that every room of every location can be walked to.

## When a check of the island fails

The message names the thing, the place in Unreal coordinates and what is wrong. Either repair it, or, if it is meant to be
so, accept it with a reason:

| Suite | Accept |
|---|---|
| findings (most suites) | `python Tools/worldtest/findings.py --accept placement "why it may stay"` |
| reference pictures | `python Tools/worldtest/golden.py --accept` |
| cost per view | `python Tools/worldtest/budget.py --accept "why"` |

The accepted findings are in `Tools/worldtest/accepted/*.json`. Those whose reason begins with `Known defect:` are real
faults of the island that wait for repair: a repaired one makes the suite ask for its entry to be removed.

## What still needs the game

- Anything only the engine draws: materials' final look, light, fog, water, particles, post-processing, animation blending.
- Frame rate. The budgets count work, they do not measure time.
- Unreal's own character movement in borderline cases of a few centimetres, and the navigation mesh it builds.
- Sound, input devices, and the screens started with `-DAUITest`, `-DACastLifeTest`, `-DALocomotionTest`, `-DABikeTest`.
- That the C++ compiles against Unreal.
