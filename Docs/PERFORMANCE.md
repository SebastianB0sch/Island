# Performance

## Measure it

```
python Tools/tour/bench.py --size 3840x2160                                   # the four graphics levels at 4K
python Tools/tour/bench.py --levels Native --save old.json                    # on the older version, after building it
python Tools/tour/bench.py --levels Native --save new.json --against old.json # on the newer one
```

It flies through the eight views of `Tools/tour/perf.json` in the uncooked game and prints the median frame time of each. If
Performance is hardly faster than Native, the game waits for the processor, otherwise for the graphics card.

## Graphics levels

PDA → Options → Graphics (`DAGraphics.cpp`; `-DAGraphics=High` on the command line). The engine itself starts every game at Epic and
full resolution. The choice is kept in `GameUserSettings.ini`, not in the save game. Playing in the editor applies the level to
the editor's own *Engine Scalability* as well.

| Level | Light, reflections | Shadows, effects, post | Rest | Rows drawn, then upscaled | at 1440p | at 4K |
| --- | --- | --- | --- | --- | --- | --- |
| Performance | medium | medium | high | 1080, at least 50 % | 75 % | 50 % |
| **Balanced** (new players) | high | high | epic | 1300, at least 58 % | 90 % | 60 % |
| High | epic | epic | epic | 1440, at least 67 % | 100 % | 67 % |
| Native | epic | epic | epic | all | 100 % | 100 % |

## What the renderer is given

`Tools/worldtest/budget.py` counts it for 151 cameras without Unreal, and `test_world_budget.py` fails when a view gets heavier.
It counts work, not milliseconds. Averages per view before and after the change of December 2026:

| | before | after |
| --- | --- | --- |
| Triangles that are not Nanite | 1 693 659 | 423 770 |
| Draw calls | 211 | 165 |
| Triangles of people | 39 582 | 28 596 |
| Plants that sway | 446 | 66 |
| Instances in Lumen's distance field, whole island | 235 211 | 41 254 |

* **Water** lies in tiles (Docs/WATER.md).
* **Nanite** for every opaque prop, and location meshes from 200 triangles (`props.nanite`, `layout.NANITE_MIN_TRIS`).
* **Not Nanite: the terrain**, 56 % of the plain triangles that are left (the sea is another 26 %). Nanite may move it by a pixel, which is the 6 cm the
  roads lie above it (`layout.RIBBON_LIFT`) from some 100 m on: they would break up in the distance. Tiles would also need
  skirts against gaps. Worth trying only with the game in front of one.
* **Distances** (`duel_academy/draw_rules.py`): a prop ends where it is 6 rows tall on a 4K screen (3 at 1080p), a sign where its letters
  are 3; what is larger than 5 m is always drawn. The layout's own distances still count where they are shorter. Lamps end where their
  light no longer shows.
* **Shadows** only from what is larger than 0.4 m, and kept from frame to frame (`RIGID`): leaves and flags move, their shadows on
  the ground do not. With `AUTO` in `level.py quiet_shadow` they do, and are drawn again in every frame; **Lumen's** coarse scene only takes what is larger than 0.6 m and no ground cover.
* **Wind**: a plant sways up to its `WindReach` and stands still before 1.1 times that, where the engine stops moving it
  at all and it is as cheap as a stone.

## What the game code does

`Tools/worldtest/perf.py` runs the real sources against a stand-in engine; `test_world_perf.py` holds the limits. Plaza in the
afternoon, per frame:

| | before | after |
| --- | --- | --- |
| Actor ticks | 1 022 | 97 |
| Component ticks | 225 | 11 |
| Rays | 286 | 23 |
| Components moved | 367 | 54 |
| Turns of the sun (each redraws every shadow it casts) | 2 | 0.09 |
| Particle instances sent | 1 882 | 32 |
| Time of the game code in the stand-in | 4.16 ms | 0.45 ms |

## Snapshot of Gate 4

**Date:** 2026-10-31  
**Machine:** Windows 11, 8 physical / 16 logical cores, 31 GB RAM, discrete GPU.  
These are smoke measurements, not a final hardware matrix.

### Packaging

| Metric | Result |
| --- | --- |
| Shipping cook | 1,590 packages, 0 errors; ~16–27 s incremental cook |
| Shipping archive | 578.96 MiB IoStore (`575.87 MiB` game container + `3.09 MiB` global) |
| Development archive | same content, logs enabled |
| Compression | Oodle Kraken, 57.77% of original |

### Runtime

| Measure | Result |
| --- | --- |
| Packaged map load | **0.88 s** (`LogLoad: Took 0.877037 seconds`) |
| Packaged title screen | **~130 FPS** at 1280×720 (on-screen counter, Shipping build) |
| Packaged 1,000 AI duels | **8.0 s** total (~125 duels/s), 0 stalls |
| Packaged puzzle + exam suite | ~0.1 s after load |
| Packaged story playthrough | 35/35 events, 39/39 duels, deterministic |
| Editor 10,000-state save fuzz | ~80 s |
| Editor 12-month simulation | <1 s after startup |

### Notes / remaining work

- The level still rebuilds navigation at runtime on first load; bakes/saves navmesh
  before final performance sign-off.
- Interior/world traversal and combat frame-time capture at 1080p/4K are still
  pending; the title screen and duel simulation are the only measured runtime
  samples.
- Packaging includes raw `Content/Data/*.json` and the 578.96 MiB pak; the
  Development archive is intentionally larger and only for test evidence.
