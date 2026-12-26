# Dressing

What stands on the finished island: 187 small hand-placed scenes, the 20 people in them, and the ground cover
along the ways. It is an overlay. `layout.json` comes out of the Blender pipeline as a whole, and one more picnic
table there re-draws the random numbers of the entire island's vegetation; the dressing is written to a file of its
own, `SourceAssets/Data/dressing.json`, and added when the level is built.

| File | What it does |
|---|---|
| `Tools/dressing_scenes.py` | the table: scenes, people, notice boards, fireflies and steam, flocks |
| `Tools/dress_island.py` | checks every item, grows the ground cover, writes `dressing.json`, draws maps |
| `Content/Python/duel_academy/dressing.py` | the merge: strict, no `unreal` import, shared by the editor build, the generator, the reachability audit and the tests |
| `Tools/export_new_props.py` | exports single new props without a layout run |
| `Tools/tests/test_dressing.py` | the merge, the scene table and the shipped file |

## Running it

    python Tools/dress_island.py                      check everything, write dressing.json (about 3 minutes)
    python Tools/dress_island.py --check --no-cover   only the scenes (about half a minute)
    python Tools/dress_island.py --map out.png        also draw the whole island
    python Tools/dress_island.py --window x y r out.png     a close-up with coordinates, for authoring
    python Tools/dress_island.py --suggest [text]     for failing scenes: the nearest place that would do (slow)

System Python with numpy and Pillow. The result depends only on the inputs. It reads the exported meshes and
`layout.json`, so **run it again after every terrain or layout stage**, then rebuild the level
(`rebuild_level_cli.py`). A prop the project has not imported yet has to be imported first: the level builder only
warns about a missing mesh and leaves its places empty.

## Scenes

A scene is an anchor in metres (x east, y north), a facing, and what stands there in the scene's own frame:

    scene("harbor", "sea benches", 98, -1101, 0, "Bench@-1.7,0,-6 Bench@1.7,0,6 Int_Binoculars@1.9,0,30^.5 ...")

`Name@dx,dy[,turn][*scale][^height]`: +x is right, -y the front, `^` stands an item on the one before it. Every
location has at least two scenes of its own, every road of more than 400 m at least three within 25 m, and no set
is used twice (tested).

Every item is checked on its own footprint: how far the ground falls under it, water and river banks, roads,
arrivals, signs and doors, the walks of the islanders, buildings, trees, props and the other scenes. One that does
not fit is an error with its name, the run exits with 1 and nothing is written. **Nothing is moved for you.** Low
things (blankets, towels, boats) lie along the slope up to 14 degrees; everything else stands upright, sunk to the
lowest corner.

People stand still (`points: []`). A person who should walk needs targets that were checked; without the key the
level builder would pick random ones. Names must be new against `layout.json` and `spawns.json`.

## Ground cover

Grass, ferns, flowers, bushes and pebbles grow where players walk: on the verges (to 8 m from the road), along
walls and terraces, on the banks of river, lake and ponds, round every arrival and through the grounds of each
location. Noise cuts the density into drifts with open turf between them. Nothing grows on roads, paving, floors,
dirt yards, steep ground or in the reach of the water; the beach only has pebbles, and tufts where the sand begins.
The open country away from the roads is left as the layout made it.

The plants join the layout's own groups under their native mesh names, behind the older ones, so the Fab swap of
the level build applies to them too and every older plant keeps its variant. The groups keep their settings: no
collision; no shadow for grass and ferns; drawn to 60 m (grass), 80 m (ferns), 70 m (pebbles), 140 m (flowers) and
200 m (bushes).

### Density

84 934 plants: 72 057 grass, 5 130 ferns, 4 502 flowers, 908 bushes, 2 337 pebbles. The whole overlay is 85 821
instances in 2.5 MB, on top of the 142 459 of the layout. `dress_island.py` prints this table on every run.

*Ground* is turf in the grounds of the location (90 m round its centre and 40 m round its arrival), or within 8 m
of the road; paving, sand, rock, dirt, water and slopes over 34 degrees are left out, buildings are not. *Before*
and *added* are plants per 100 m2 of it; *things* are hand-placed items in the same circle or strip.

| Location | Ground m2 | Before | Added | Things |
|---|---:|---:|---:|---:|
| `academy` | 272 | 2.2 | 21.7 | 0 |
| `plaza` | 768 | 11.7 | 10.0 | 35 |
| `harbor` | - | - | - | 43 |
| `lighthouse` | - | - | - | 18 |
| `slifer` | 11740 | 3.6 | 11.7 | 35 |
| `ra` | 20680 | 2.1 | 24.4 | 29 |
| `obelisk_boys` | 29272 | 1.0 | 14.6 | 23 |
| `obelisk_girls` | 27792 | 2.5 | 22.5 | 30 |
| `lake` | 4104 | 4.0 | 36.8 | 8 |
| `waterfall` | 14392 | 2.4 | 13.0 | 11 |
| `volcano` | - | - | - | 0 |
| `abandoned` | 18916 | 3.7 | 17.3 | 25 |
| `gym` | 4904 | 11.9 | 14.6 | 58 |
| `beach` | 16124 | 3.6 | 15.2 | 26 |
| `hotsprings` | 12724 | 2.6 | 16.7 | 26 |
| `forest` | 28312 | 2.8 | 7.7 | 5 |
| `millbrook` | 22988 | 3.3 | 12.6 | 31 |
| `willow_pond` | 23292 | 3.9 | 17.6 | 29 |
| `fishers_cove` | 15616 | 5.3 | 14.0 | 34 |
| `cliffs` | 9940 | 2.0 | 29.7 | 16 |

| Road | Ground m2 | Before | Added | Things |
|---|---:|---:|---:|---:|
| `main_road` | 13952 | 3.0 | 27.2 | 21 |
| `to_slifer` | 12644 | 2.6 | 28.0 | 23 |
| `to_ra` | 6412 | 2.9 | 34.8 | 20 |
| `to_obelisk` | 7740 | 2.0 | 30.8 | 12 |
| `to_girls` | 8556 | 2.9 | 31.2 | 10 |
| `girls_jetty` | 652 | 0.6 | 32.5 | 3 |
| `lake_walk` | 5288 | 3.0 | 31.0 | 8 |
| `to_abandoned` | 9400 | 2.7 | 30.2 | 15 |
| `to_gym` | 4860 | 3.3 | 25.8 | 15 |
| `to_springs` | 13476 | 3.5 | 29.2 | 12 |
| `volcano_trail` | 5964 | 0.8 | 38.1 | 25 |
| `forest_trail` | 15944 | 2.5 | 24.5 | 14 |
| `breakwater` | - | - | - | 3 |
| `to_heliport` | 1588 | 3.5 | 27.0 | 5 |
| `to_cliffs` | 7312 | 2.4 | 23.8 | 16 |
| `pond_lane` | 2996 | 1.7 | 37.0 | 11 |
| `cove_lane` | 1848 | 1.6 | 25.1 | 4 |
| `mill_lane` | 896 | 0.2 | 33.5 | 5 |

A dash means less than 200 m2 of turf: the harbour is paved, the lighthouse stands on rock, and the volcano's
arrival lies on ash at the crater. The academy and the volcano show 0 things because their scenes lie outside those
circles: the academy's on the terrace (the nearest scene is 47 m from the arrival), the volcano's along its trail
(75 m). The crater rim itself is bare.

## Fires, lamps and small life

The overlay brings what the layout stage would have given a prop: a night light for lamps and lanterns, and for a
campfire a light, sparks and a thin smoke. There are 41 lights (night only, without shadows), 23 emitters, 10
notice boards that can be read and 13 flocks: eight of songbirds, one of gulls, four of butterflies over flower
beds (`EDABirdKind::Butterfly`, gone at night).

## New props

Market stalls (fruit, bread, fish), beached boat, net rack, vegetable bed, laundry line, campfire, rope coil,
notice board, picnic blanket, beach towel, surfboards, sandcastle, log pile, hay bales, hand cart, pallet with
sacks, fishing rod, telescope, barricade, cairn, towel rack, card spread and flower tub, in
`Tools/dai/assets/props.py`. A further one:

    blender --background --factory-startup --python Tools/export_new_props.py -- SM_MyProp --preview <dir>

That writes only the named FBX files and their `assets.json` entries; the preview shows them beside a figure of
1.72 m. A later layout run exports them like every other prop.
