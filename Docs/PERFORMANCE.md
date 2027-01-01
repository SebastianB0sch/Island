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

## What a pixel costs

`python Tools/worldtest/pixels.py` counts the textures a pixel reads, over the 73 views of the camera tour and the scenes, and
`test_shader_branches` holds the numbers. Averages per pixel of the material:

| Material | Share of the screen | Texture reads before | now |
| --- | --- | --- | --- |
| Ground (`M_DA_Terrain`) | 32 % | 57 | 20.1 |
| Sea and lake (`M_DA_Water`) | 17 % | 27 | 13.3 |
| Roads (`M_DA_Road`) | 1.5 % | 57 | 13.0 |
| Rivers (`M_DA_River`) | 1.1 % | 29 | 11.0 |
| **A pixel of the screen, all materials** | | **25.8** | **10.9** |

The ground has eight layers of four textures each, and a spot shows 1.3 of them on average. A texture sample of the material
editor is read whether it is seen or not, so these four materials read through branches of the shader instead (`Graph.reads`
in `materials.py`): a layer only where it lies, the side projections only on cliffs, the wash only by the sea, caustics only
under water, a band of ripples only where a pixel can show it, foam only where there is some. The branches change
no picture: the water is the same to the last digit, the ground to within half a step of an 8-bit colour.

Three of the saved reads went back into the ground (17.0 without them). Every loose layer lies in two ways, in patches of some
6 m, as it is and turned by 67 degrees, so that a texture of a few metres no longer draws a grid over a plain
(`TURNED_LAYERS`); and every layer changes its tone over some 6 m and 60 m, lush to dry, near and far alike (`GROUND_TONES`).
The sums of the materials grew from 397 to 526 per pixel of the screen with all this.

If an engine version does not compile the branches, `_built_with_branches` notices and builds the material from plain samples;
the log of Build Island then says "no branches on this engine". These are counts. What they are worth in milliseconds has not been measured.

### Leaf cards

The leaves of the broad trees, pines and low bushes are photographs of a twig on rectangles, of which the leaves fill 16 % (the pine 24 %).
The graphics card looks the texture up for every pixel of such a card, in the picture and in each shadow map. `Tools/dai/trim.py`
cuts the cards to an outline of six corners round the twig: 55 % of the card for the broad trees and the bush, 68 % for the pines.

| Leaf cards looked up per pixel (stand-in, `Scene.layers`) | before | after |
|---|---|---|
| 73 views, mean | 0.28 | 0.17 |
| in the forest | 2.22 | 1.26 |
| the forest from the sun, as its shadow maps are drawn | 3.46 | 1.94 |

134 of 4.2 million pixels differ (rounding at the edges of leaves). The price: four triangles a card instead of two, so
`SM_BroadTree_A` has 36,710 instead of 24,230 (Nanite). The triangle budget rose by more than that in some views, because its
rays take a card for a solid wall, and now see past corners that were empty all along. What this is worth in milliseconds has
not been measured.

Leaves that are modelled leaf by leaf (the palms, `SM_BroadTree_C`, `SM_Bush_A`) and 26 materials of household things were drawn
as cut-outs although their textures have no hole. They are opaque now (`"holes": false` in the palette, `M_DA_PBRFoliageWhole`,
`M_DA_ToonWhole`): 8,366 objects, but only 0.75 % of the pixels on average, 6 % where palms stand close.

All plants are also built with Nanite's "Preserve Area", so that crowns do not thin out from afar.

Cut-out leaves are also a matter of looks. What lies between the blades of the grass was black, and the smaller copies of the
texture, which are read from afar, mixed it in. `Tools/dai/leaves.py` fills the gaps of every plant with the mean colour of the
leaves around, so that it has the same colour at any distance (the grass was off by up to 0.07 of 1, now 0.01; the leaves of
the white bush by 0.26, now 0.05), and lifts the grass to the green of the lawn under it. No texture has more texels and no
read was added.

### Looked at, and nothing to gain

- See-through surfaces do not pile up: 0.21 layers a pixel over 73 views, of which 0.18 are the sea, the lake and the rivers.
- Every mesh whose material moves it (wind, waves) keeps its cached shadow (`quiet_shadow` in `level.py`) or casts none.
- Of the looks at leaf cards that are left, 84 % are the three large trees. Outlines of twelve corners instead of six would
  save another eighth of their area, for two and a half times the triangles.
- Shader precaching is on by default (Epic, "PSO Precaching"); there is nothing to set.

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
