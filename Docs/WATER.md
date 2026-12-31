# Water

The sea, the lake, the rivers and every fountain share one water model. The pipeline defines it
(`Tools/dai/water.py`, `Tools/dai/terrain.py`), writes it to `SourceAssets/Data/water.json` and a handful of
textures, and both the Unreal materials and the C++ gameplay code read the same numbers - so a boat rides the
wave that is drawn under it.

> **Status.** Built, compiled and judged by eye in Unreal 5.8 through the camera tour (`Tools/tour/water.json`). The
> waves are also checked outside the engine: the C++ header is compiled and compared with a Python reference, and the
> material graphs are built against a recording stand-in for the `unreal` module and evaluated
> (`Tools/tests/test_water_engine.py`). What nobody has checked yet: [Still open](#still-open).

## Waves

A wave set is up to twelve Gerstner waves (`MAX_WAVES` = `DAWater::MaxWaves` = `WAVE_SLOTS`; a test compares them). Wave *i* has a unit direction `D`, wavelength `L`, amplitude `A`,
choppiness `s` (0..1), phase speed `c` and phase `phi`:

    k = 2 pi / L        omega = k c        theta = k D.p - omega t + phi
    offset.xy = sum D (s A m) cos(theta)
    offset.z  = sum A m sin(theta)
    normal    = normalize(-sum D.x k A m cos, -sum D.y k A m cos, 1 - sum k s A m sin)
    fold      = sum k s A m sin(theta)                 (whitecaps where it is among the highest)

`p` is the resting position of a point of the surface, `t` game time, `m` the wave mask there. Because the waves
also move the water sideways, the height at a fixed spot is found by inverting the displacement
(three fixed-point steps `q = p - offset.xy(q)`).

| Set | Waves | Wavelengths | Amplitudes | Where |
|---|---|---|---|---|
| ocean | 12: eight of wind sea, four of swell | 21 - 148 m | 5 - 18 cm (1.3 m significant height in open water) | `M_Ocean` |
| lake | 3 | 6 - 11 m | 2 - 4 cm | `M_LakeWater` |

Only waves the meshes can carry are in the sets - at least four grid cells per wavelength (5 m cells at sea,
1.5 m on the lake). Everything shorter is in the [ripples](#ripples) and the roughness.

The ocean set lists its steepest waves first: the material looks for the foam of the last seconds in the first six
(`TRAIL_WAVES`). `water.json` also gives `fold_ref`, the fold that only 2 % of open water exceeds at any moment -
where whitecaps start - and `fold_ref_trail`, the same for those six.

The same formula exists three times, deliberately small each time:

| Where | For |
|---|---|
| `Tools/dai/water.py` (`offset`, `height_at`, `normal`) | reference, tests |
| `Public/DAWaterWaves.h` (`DAWater::Evaluate`, `FWaveField`) | buoyancy, swimming, wading |
| `M_DA_Water` in `Content/Python/duel_academy/materials.py` | what is drawn |

## Island-wide maps

Written by the terrain stage, in the terrain's own layout (row 0 = north):

| Texture | Channels |
|---|---|
| `T_WaveMask` (256²) | R = wave amplitude scale. 1 in deep open water, small in the shallows, in coves and in the harbour basin behind the breakwater, 0 at the edge of the terrain domain (the coarse far sea stays flat). The lake is 1. G = how far the wash runs up the beach: full on an open coast, nothing in coves and in the harbour. B = how high breakers stand: open coast times shallow water, 0 at river joins. Both waters' waves fade to 0 over the last 60 m to where a river joins (`JOIN_CALM_M`). The same bytes are in `water.json` for the C++ side. |
| `T_WaterShore` (2048², RGBA) | R = water depth (0 at the waterline .. 1 at 8 m), G = distance from the shore into the water (1 at 40 m), B = height of the ground to the water beside it (0 = 1.25 m above, 0.5 = the waterline, 1 = 1.25 m below; dry land 10 m away is 0), A = how far up a beach (1 at the waterline, 0 four metres up; the wash reads it) |

`T_WaterShore` drives the shoreline foam, the depth tint of the water, and - in the terrain material - the
caustics under shallow water and the dark wet band along every bank and beach. B is a height and not a band on
purpose: heights run on in a line between two cells of 1.5 m, as the ground itself does, so the wet edge follows the
water to a few centimetres. Up to 20 cm above the water and everywhere below it green ground turns to mud.

## What made shallow water milky

Three mistakes looked like one white veil over every shore (switch them off one at a time with `run_tour.py --exec`:
`ShowFlag.Specular 0`, `r.Water.SingleLayer.Reflection 0`, `ShowFlag.Fog 0`):

* wet ground was as smooth as a puddle and mirrored the sky over its own darkening: a pale kerb along the rivers;
* the bed kept that gloss under water. Water against wet stone reflects next to nothing, so `Specular` goes to 0.04 there;
* a flat plane with a normal map shows the ripples that lean away as often as those that lean towards the eye. From low
  down the first are hidden behind the second, so the normal leans to the camera by what one would see (`_facing`).

A fourth was the exposure of the whole level: `auto_exposure_bias` was +0.6 and is 0.35 (`level.py`). It acts on
everything, not only on water. Film with `settle` at 240 frames or more, or the exposure has not adapted yet.

## The bed

(`_sea_bed`, `_terrain_finish` and `_swash` in the terrain material.)

* Under the sea the sand is pale; the water does the darkening. With the tone of damp sand, and the
  orange of the dry beach, every shallow was brown as tea. A greyer sand still (1.42, 1.78 for green and blue in
  `_sea_bed`) is clearer turquoise at eye height and milky from above; the judges called it even.
* Where waves reach, the ripples of the wind are gone, from the relief and from the colour.
* The wet edge may wander by 5 cm of height at the sea (22 cm inland). On a flat beach 22 cm are metres of sand, and
  the edge passed for the shadow of a cloud.
* Sea grass lies in patches from 1.5 m down, frayed by the relief of the foam texture. `T_WaterPatches` alone is too
  smooth for that: it gave round discs and, here and there, an edge as straight as a ruler.
* Caustics are the square of the net (thin bright lines; as it is, the net reads as dark cells), slightly bent, only
  from some 40 cm down, only in places, and not under a low sun. Bent four times as far they looked like the grain
  of wood.
* The B channel of `T_WaterFoam` (bubbles) is a field of dots. It is fine as grain from afar and printed cloth when
  enlarged: the wash does not use it.

## Tileable textures

`Tools/dai/water.py build_textures` (part of the `textures` stage):

| Texture | Content |
|---|---|
| `T_WaterRippleL_N`, `M_N`, `S_N` | waves of 3 - 9 m, 0.9 - 3 m and 0.15 - 0.9 m that run towards +u, on tiles of 40, 13 and 3.5 m, with narrow crests and wide troughs; rms slope 0.25 each |
| `T_WaterDetailN` | (rivers) wind ripples and capillary waves from a Phillips spectrum (two crossing wave trains) |
| `T_WaterFoam` | R foam as a relief with evenly spread values: flooding it up to 1 - c covers a share c, first in patches, then in threads; G lacy foam network, B fine bubbles |
| `T_WaterPatches` | three independent smooth fields with evenly spread values: where a breaker breaks, gusts, the size of a whitecap, the unevenness of the wash. `T_Noise` is grain and no substitute: it tore breakers into flecks of a metre |
| `T_Caustics` | the light net on a shallow bed: sunlight refracted by a rippled surface and counted where it lands |
| `T_Ripples` | rain-ring data (R ring profile, GB direction, A time offset) for fountain basins and pools |

## Materials

| Master | Palette kind | Used by |
|---|---|---|
| `M_DA_Water` | `water` | sea, lake: Gerstner displacement, analytic normal + four bands of ripples (the longest tile twice, enlarged the second time), light through the water, breakers and shoreline foam with lapping bands, whitecaps with trails, white water under the falls |
| `M_DA_PoolWater` | `pool` | fountain basins, hot springs, interior pools: still water with rain rings and, by day, caustics on the floor |
| `M_DA_River` | `river` | rivers, the creek, the pond: flows along the mesh's UV0.v, foam in the rapids and along the banks |
| `M_DA_Waterfall` | `waterfall` | the falls, the spouts of the hot springs |
| `M_DA_WaterFlow` | `flow` | fountain sheets, jets and foam |
| `M_DA_SurfSpray`, `M_DA_RapidSpray` | `surfspray`, `rapidspray` | spray of the breakers and of the rapids |
| `M_DA_WetStone` | - | decal: wet boulders and piers |

Palette keys are documented at the top of `Tools/dai/palette.py`; every one ends up in a parameter of the instance.
`M_DA_Terrain` and `M_DA_Road` belong to the water too: wet band, darker submerged ground, caustics and the wash.

### Light

All three water masters are *single layer water*. What the engine does (`SingleLayerWaterShading.ush`) and what
follows from it:

* Scattering and absorption are per **centimetre**. The palette has them per metre (`scatter`, `absorb`, times
  `turbidity`); `_water_body` converts.
* The bed is dimmed twice, over the view ray and over the light's way down. From above that is
  `exp(-2 (scatter + absorb) depth)`. The sea leaves (0.28, 0.67, 0.73) of the light at 1.5 m, (0.02, 0.30, 0.39) at
  4.5 m and nothing to speak of from 15 m on.
* `scatter / (scatter + absorb)` alone is the colour of deep water. To make water clearer without changing its hue,
  scale both.
* The view ray is taken as straight. At a grazing angle that is several times the real way through the water, and a
  shallow would turn opaque when seen from the beach. `PathCorrection` scales the coefficients to the refracted ray.
* Base colour is multiplied by opacity, so the foam goes into base colour at full brightness and into opacity as its
  coverage.
* Specular 0.255 is water (reflects 2 % straight down); the default 0.5 is glass.
* Refraction shifts the bed by the difference between the rippled and the flat normal, whatever the depth or the
  distance. The graph scales it by depth / distance and caps it.
* A reflection that points below the horizon finds the sea bed and shows bright sand. `_lift_reflection` turns the
  normal just enough that every mirrored ray goes up.

### Ripples

Each tile of ripples is laid twice, 20 degrees either side of the wind, and each copy moves along its own direction at
the deep-water speed of its waves: the long ones overtake the short ones, as on real water. Their slopes come from the
wind (`ripple_slopes`: Cox and Munk's mean-square slope less what the Gerstner waves already have).

A wave smaller than a pixel cannot be drawn, but it still spreads the reflection. Whatever fades out of the normal
with distance goes into the roughness (`roughness^4` = mean-square slope), Gerstner waves included. This is what
stretches the sun's glitter path and keeps the far sea from being a mirror. The rivers' three layers of tiles fade out by the
same rule; the mip-maps alone keep them too long, and trees mirrored in the river broke into green specks.

`pixel_angle` says how early that happens (0.001 = one pixel; the lake has 0.002, which calms its reflections).

### Foam and wash

* Foam has a body (`_foam_body`): thin foam is a grey film of bubbles with water between them; only thick foam is closed
  and white, and it has a bright side towards the sun and a shaded one. Even coverage at full brightness is paper.
  In the rivers the slope of its relief also bends the normal, and `T_WaterFoam` B is froth: the walls of small bubbles.
  On the sea and the lake two nets of bubbles, a hand and 2 cm wide, tear the thin foam and shade the thick; the stronger one
  counts, their mean was an even grey.
* Breakers: on an open, shallow coast (`T_WaveMask` B) every band of the wash stands up as a wave with a steep face towards
  the beach. `_surf_lift` moves the mesh, `_surf_relief` shades it, and the height is the exact integral of the shaded
  slope (tested), so light and shape agree. `SURF_HEIGHT` is the slope of the face (0.95 with three bands); the crest
  leans over towards the beach. Along the coast they break here and not there (`T_WaterPatches`). The white starts half-way
  up the face, water before the foot is churned, and the foam thins out behind. On the face the foam's pattern is shifted
  by the height, or it is drawn out into strands. A river mouth takes the same from `SeaSurfHeight`.
* Spray (`SM_SurfSpray`, `M_DA_SurfSpray`): small cards along the breaking coast, closed until a crest passes, then torn off
  it and gone in 0.17 of a period. They run on the breakers' own clock, cost nothing on the game thread and are lit from
  above like the foam (volumetric lighting picked up the sand and made white water brown).
* Under the falls (`_plunge`) the lake is white with holes in it, scraps of foam drift out over four times the radius, and
  broken rings run outwards. The place comes from the "waterfall"
  special in `layout.json` (`_set_plunge`) and follows the mesh (`FALL_OUT` in `assets/features.py`); the radius is
  `PLUNGE_RADIUS_CM`.
* Whitecaps sit where the fold exceeds `CrestStart` x `fold_ref`, less in a lull and more in a gust (`Gusts`, areas of
  hundreds of metres that move with the wind), and no two crests break equally far (`CrestVariety`). A crest never
  closes entirely. The same question asked 0.8 s and 2 s back in time
  gives what the crest has left behind; it lies still, tears into threads and fades.
* One clock, `ShoreSpeed` washes per second (uneven along the coast by `ShoreWobble`), moves the foam bands on the
  water and the wash on the sand (`_swash` in the terrain material): a film of water runs up as the band arrives, with
  foam on its edge, and leaves the sand dark. The damp sand reaches a good way past the foam (the wave before ran farther),
  is smooth and shines, and dries out over its last stretch: with a clean edge it was a sheet of plastic. The beach takes the sea's values, so they cannot drift apart.

* Waterline: the engine fades the reflection of single layer water out over the last 50 cm it is looked through
  (`ShoreOpacity` in `SingleLayerWaterComposite.usf`), which airbrushes every edge. By the sea and the lake the ground under
  the water mirrors what is missing. Not along rivers: there the height map is some centimetres off, and the mirror was a
  pale line up the bank.

### What the upscaler has to know

The picture is drawn at part of its size and put together from the last few frames. The upscaler follows every surface
by its motion vector, and a texture that slides over a mesh has none: for a long time it averaged the ripples into haze
and wiped the foam of the rivers into brush strokes, and no change to the textures could bring them back (compare with
`r.AntiAliasingMethod 0`: everything was there). `_temporal` in `materials.py` now tells it two things:

* **Where the water was** (motion vector world offset). `M_DA_River` knows it exactly: `Flow` down the stream; its layers run at 0.88 to
  1.07 of that. On the sea and the lake ripples run in all directions, so it gets their mean, the wind; foam lies still,
  and so does all water less than 2 m deep, where one looks at the bed (told to run, the light net on the sand was wiped
  into scratches; all three judges saw it).
* **How far to trust old frames** (`responsive`, 0.5 = distrust them). Above 0.5 they are thrown away: a little sharper
  still, but the grain of the reflections shows and flickers.

Both need `r.Velocity.PixelShaderMotionVectorWorldOffset.Supported=1` and `r.Velocity.TemporalResponsiveness.Supported=1`
(`DefaultEngine.ini`; read at the start, and changing one compiles every shader again). Without them the materials
still work and the smear is back. Falls and spray are translucent and have no motion vectors.

### Wet stone

Ground near water is dark by its height (`T_WaterShore` B). Boulders and piers have materials of their own, some of
them from Fab packs, so they get a decal each (`M_DA_WetStone`): dark and glossy below the water and up to an uneven line
a hand above it. The layout stage writes every rock with its foot in water (`Data/wet_stones.json`); `level.py` lays a decal
where the mesh it really placed sticks out. The rocks of the Fab packs are up to twice as tall as the pipeline's own.

Round the foot of the falls one large decal (`M_DA_WetFalls`, `level.py wet_falls`) soaks boulders, bank and cliff some
metres high. It stops at the water: stones in the lake have a decal of their own.

## Meshes

* `SM_Ocean` - a 5 m grid over the whole terrain domain wherever there is sea, then rings of doubling cell
  size out to 20 km, stitched 2:1 so the displaced part has no T-junctions. Where breakers stand (`water.surf_zone`) each
  cell is split six ways, under a metre, with fans in the neighbours: about 1 million triangles in all.
* All sheets lie in tiles (`terrain_mesh.WATER_TILE_M`: sea 384 m, lake and spray 192 m, rivers 96 m), named
  `<sheet>_<column>_<row>`, so that only those in the picture are drawn: as one mesh each, the whole sea was drawn whenever a
  corner of it was. Neighbours share the places and normals of their edges; no wave opens them. `SM_Ocean` itself is
  only the far rings.
* `SM_SurfSpray` - 37 893 tiny quads in the same zone; the material opens them.
* `SM_LakeSurface` - a 1.5 m grid over the lake and its arms.
* `SM_River_<Name>` - a 1.5 m grid over each river (a grid cannot fold over itself in a tight bend or a round
  pond the way a ribbon does), 25 cm where the water is white and round everything that stands in it. UV0 = (metres
  from the left bank, metres downstream), UV1 = (foam, bank). The importer keeps these UVs in 32 bits
  (`mesh_rules.needs_exact_uvs`, also for roads, bridges and the volcano's summit): at 16 bits a coordinate past 1024
  moves in steps of a metre and the foam is smeared into strokes.

## Rivers

`config.RIVERS` lists centre lines and widths only. The terrain stage does the rest (`terrain.py`
`river_profiles`, `carve_rivers`):

* the water level is the highest a river can have - just below the ground along its line, never rising
  downstream - so it pools on flats, runs down slopes as rapids and cuts a gorge only where a ridge is in the way;
* the channel is cut after everything else on land: a flat bed, banks at about 30 degrees, a low levee where the
  ground beside it lies below the water;
* wherever a path crosses, the road profile is held clear of the water and a bridge record is written; the
  layout stage builds the bridge (`assets/bridges.py`: stone arches under the paved roads, timber trestles on
  the trails).

Today: the **Academy River** (lake -> past the academy and Millbrook -> Willow Pond -> the sea below the gym,
1.9 km) and the **Forest Creek** (a spring in the forest -> the east coast, 0.7 km), with six bridges.

Where a river meets the lake or the sea its surface dips under the other one. `M_DA_River` turns into that water
on the way - over the last metre above the sea, and over 3 cm of fall (some 40 m) below the lake: colour with the
shallow-water tint, ripples, shore foam and gloss, from the same graph functions as `M_DA_Water`. The instance
gets the values of both waters from the palette (`Lake...` / `Sea...` parameters, `LakeLevel`). Rapids that fall
through the lake's level elsewhere stay rapids. The river's normal is moved to world space for this with a
Transform node; if the editor refuses it, the river keeps its own ripples to the end. The swell of the open water
is not carried up the river: `T_WaveMask` lets it die out before the river begins, for the material and for
`ADAIslandManager`'s buoyancy queries alike.

### Rapids

Where a river falls fast enough to turn white, its mesh has standing waves (`terrain_mesh.rapid_waves`): water runs through
them, they stay where they are, so they cost no more per frame than a flat surface. Sharp crests and long troughs some 2 m
apart, bent into a tongue pointing downstream, moved about and broken up from place to place - evenly spaced they were
corrugated iron. They are white on the crests, fade out at the banks and lie flat in calm water. `RAPID_WAVE_M` is their
height, `RAPID_FOAM` how white the water must be to have them.

Water piles up against whatever stands in it, dips along its sides and trails a V behind it (`pier_wave`): the piers of the
stone bridges (`bridges.stone_piers`) and the boulders of the layout that break the surface or end less than 40 cm under
it, which also get a collar of broken water. The boulders are only known at the end of the layout stage, so that stage writes the river meshes again
(`layout.shape_rivers`).

Where the bed falls by more than 13 to 22 % the brook runs in steps (`brook_steps`): level pools some 3 m long, a bent and
broken lip, a drop, churning water at its foot that clears before the next lip. As an even slope it was a film on a
ramp. Lips stand at most 30 cm over the even slope and pools as far under it; the bed lies 60 cm down.

Small squares on the whitest water (`SM_RapidSpray`) throw drops again and again (`M_DA_RapidSpray`): now a high puff,
now none, carried downstream and down again.

White water is full of air: `M_DA_River` makes it cloudy an arm's length down (`RapidsAir`). As clear as the pools, the
boulders in it stood in glass; in jade, which is glacier water, all three judges took it for paint. The game does not know these waves: `QueryWater` answers with the level below them.

The look (`M_River`): three layers of ripples (tiles of 3, 1.3 and 0.47 m) at a low `wave_strength` (0.15) - at 0.34
nothing on the banks was mirrored and the surface was frosted glass - and an olive body. The turquoise of the lake is
wrong between banks of earth.

## Falls and fountains

The falls come down among boulders (`features.py rockfall`), not on a lawn. All of them stand on dry ground: the shaded
side of a big stone in water this clear is a black patch with hard edges. (Not a reflection and not the decal: it stays with
either switched off.) Waves of 2 m, 1.1 m and 60 cm run out from the foot (`_plunge`).

The sheet of the falls heaves by up to 45 cm and tears at its edges; mist and spray stand along its foot. Jets pinch
into beads as they fall (`clump`, `neck` of `M_FountainJet`, more in `M_FountainJetFall`). These masters set
`enable_responsive_aa`, or the temporal anti-aliasing averages drops and torn edges away.

## The lake's arms

`config.LAKE_INLETS`: an arm of the lake is a polyline with the water's half width at each point, from its
head out into the open lake (today one: the inlet that reaches the girls' dorm jetty). `shoreline.inlet_q`
gives it as the lake's own normalised radius, which the terrain stage merges with the ellipse's - one
shoreline, one water raster, the same sand and bank shaping - while the arm keeps a bed of its own (`depth`
along the middle) and banks `bank` metres wide per unit of q. `water.json` lists the arms under `inlets`;
the engine's lake test is the ellipse, so `level.py` adds them to the island manager like the rivers: still
water at the lake's level, without the lake's wavelets.

## Gameplay

* `ADAIslandManager::QueryWater` / `GetWaterSurfaceZ` answer for any location: river, lake or sea, waves
  included. Rivers and ponds are wading water (never deep enough to swim); the swimmer rides the swell.
  **The breakers are not included**: near an open beach the drawn water can stand up to some 0.7 m above what gameplay
  is told, for a second or two. Harmless for wading, visible on a swimmer or a boat left there.
* `ADAFloatingActor` samples the surface at bow, stern, port and starboard and follows heave, pitch and roll
  through a damped spring - the ferry in the sheltered basin barely moves, a buoy outside it bobs.
* `ADAEmitter` kind `Jet` throws ballistic droplets along a fountain jet's path and splashes where they land;
  `Fireflies` drift along the banks at night.

## Tuning

The look, without touching the island: change `Tools/dai/palette.py`, then

    python Tools/refresh_water.py --look
    UnrealEditor-Cmd DuelAcademyIsland.uproject /Engine/Maps/Entry -ExecutePythonScript="<abs path>/Content/Python/rebuild_water_cli.py" -RenderOffscreen

The first writes the water entries of `materials.json` and nothing else; the second imports the water textures, rebuilds
the masters and their instances, waits for the shaders and fails when one does not compile. Keep both
`/Engine/Maps/Entry` and `-RenderOffscreen` in the command. With the island open the graphics driver hung four times out
of four. On the empty map with an editor window, seven runs were fine and then two in a row died presenting that window
(`887A002B`, cause not found); offscreen the next three went through. A run that dies halfway can leave a master
deleted, so run it again until the log says "water rebuild succeeded": Unreal can return exit code 0 after a failure.
Numbers can also be tried on the open instance (`MI_M_Ocean`, ...) and carried back into the palette.
`Tools/build_freshness.py` still calls the content stale afterwards, because `materials.json` is newer than the last
build of all materials: run Build Island before packaging.

| If | then |
|---|---|
| the bed shows too far down / too little | scale `scatter` and `absorb` together (0.7 - 1.5) |
| shallow water lacks turquoise | `shallow_absorb` up (0.6 - 1.3), `shallow_scatter` (1 - 2.5) |
| the surface is too lively / too flat | `wave_strength` (0.6 - 1.4), or `ripples` for one band |
| it glitters too broadly / the far sea is a mirror | `rough_max` (0.25 - 0.45) |
| the glitter flickers | `rough_near` (0.06 - 0.14), `responsive` down (0 - 0.5) |
| too many / too few whitecaps | `crest_start` (0.8 - 1.2), `crest` (0 - 1), `trail` (0 - 1) |
| whitecaps stand in even rows / in too few places | `gusts` (0 - 1.5) |
| whitecaps are all of one size | `variety` (0 - 1) |
| breakers are too high / the coast is a pond | `surf` (0 - 0.8) |
| whitecaps look like solid patches / are too thin | `streaks` (0 - 1) |
| rapids are too white / too bare | M_River `rapids_cover` (0.5 - 1; 0.74) |
| crests glow too green against the sun | `crest_glow` (0 - 3) |
| the bed swims too much | `refraction` (0.03 - 0.12), `refraction_max` (0.02 - 0.08) |
| the wash is too busy | `shore_speed` (0.08 - 0.16), M_Terrain `swash_reach` (0.3 - 1), `swash_foam` (0.6 - 1.4) |

Other changes:

* Wave sets: `OCEAN_WAVES` / `LAKE_WAVES` in `Tools/dai/water.py`, then
  `blender --background --factory-startup --python-exit-code 1 --python Tools/refresh_water.py` (rewrites the sets in
  `water.json`, the water textures and G of `T_WaveMask`), `rebuild_water_cli.py` and - the level holds a copy for
  everything that floats - `rebuild_level_cli.py`.
* The sea bed: `terrain.py foreshore` lets it fall away evenly from the waterline (1 : 18, steeper farther out; a step
  is filled by at most 1.2 m). In front of beaches, not of cliffs, it runs out gently: 1.6 m deep at 30 m, 8 m at some
  145 m. From eye height a bed that is 8 m deep after 50 m shows the whole passage from sand to deep blue as one hard
  line. It changes ground under the sea only; land, waterline, rivers and the harbour basin stay, and
  so does the depth at a pier (`config.MOORINGS`).
* Calmer or rougher coast: `wave_mask` in the same file, then the terrain stage.
* A new river: add it to `config.RIVERS`, run `terrain meshes layout`. A new arm of the lake: add it to
  `config.LAKE_INLETS`, the same stages.

### The light around it

Water shows the sky, so the sky decides much of its colour. The sky and the clouds were some three times too dark next to
sunlit sand. `level.py` now sets `cloud_scattered_luminance_scale` 4.5 on the sun, fog density 0.009 from the camera on, and
vignette 0.1; `ADAIslandManager` raises the sky's brightness by day (`SkyLuminanceDay`) and takes it back at night, when the
brighter sky looked like daylight. These belong to the level: `rebuild_level_cli.py`, after the C++ is compiled.

Two dark green stains lay in the shallows off the beach for the first half minute after loading. They are the terrain's: Lumen
lights the world with a coarse copy of every mesh (its distance field), and that of a 384 m tile stood above the bed in places and
kept the sky's light from it. `mesh_rules.light_detail` makes the copy twice as fine for the 50 tiles that are not deep sea; four
times as fine looks the same. It is set at import, or by `reconfigure_meshes_cli.py` (6 minutes) for meshes already there.

## How real it looks

Judged blind on 2026-12-26, in pairs of stills (by 3 AI agents, not by people; 28 ratings a round unless noted; 5 = a decent game, 7 = a very good realistic
game, 10 = a photograph):

| Round | New | Old | New better / same / worse |
|---|---:|---:|---|
| 10: new look against commit e7135383 | 5.7 | 4.1 | 25 / 0 / 3 |
| 13: breakers with height and spray against round 10's water | 5.4 | 4.8 | 13 / 15 / 0 |
| of these, the six views with surf | 5.9 | 4.3 | 9 / 0 / 0 |
| 17: rivers only (11 views, 33 ratings): standing waves against flat rapids | 5.1 | 3.4 | 25 / 8 / 0 |
| 21: rivers: motion for the upscaler, steps, spray and wet stone against round 17's | 5.8 | 3.8 | 33 / 0 / 0 |
| 22: sea, lake and falls (14 views, 42 ratings), the same two versions | 6.1 | 5.9 | 14 / 28 / 0 |
| 23, 24: the same views with the reflection denoiser on, against round 22's: **rejected** | 5.3 | 5.7 | 19 / 11 / 45 |
| 25: rivers: foam with relief and froth, denoiser off again, against round 22's | 5.4 | 5.4 | 9 / 22 / 2 |
| 26: sea, lake and falls: wet sand, waterline, churned pool, against round 22's | 5.9 | 5.8 | 19 / 20 / 3 |
| 27: brighter sky, foam that tears on the sand, turquoise shallows, against commit c53010d0 (21 stills, 63 ratings) | 5.9 | 5.1 | 51 / 11 / 1 |
| 28: that with calmer reflections, a darker lake and the rocky falls, against the same commit | 5.8 | 5.1 | 52 / 8 / 3 |
| 29: no ruled line between green and blue, foam with bubbles, against round 28's with dry boulders | 5.6 | 5.5 | 22 / 24 / 17 |

Round 28's boulders partly stood in the lake, and all three judges disliked the black patches under them. They stand dry now;
that picture was not judged again.

Round 29 is a gain on the beaches and in the cove (beach out to sea, cove and beach under a low sun: 9 of 9 votes) and a draw
elsewhere. It lost the shallows from above and the lake under a low sun (0 of 3 each), both over dark patches. Those in the shallows were
not the water but its light (see "The light around it"), and are gone; the pictures were not judged again.

Rounds 27 and 28 were judged on stills from the Unreal editor, not from the game. Mist and spray of `ADAEmitter` exist
only while the game runs, so no still shows them, and the judges miss them at the falls and the fountain.

Scores of different rounds do not compare: the same pictures get more or less beside another rival. Best are the coast from
above, the cove, the quay and the harbour (7), weakest the falls, the lake and the surf under a low sun (5). Rounds 25 and 26 gained little: preferred where they
differ (open beach, cove, falls, mill), hardly higher in score. It is a good game's water
and no photograph.

What still gives it away, by the judges:

* Breakers begin and end abruptly and leave little white water behind; from above their foam looks combed. Whitecaps far out
  and the wash on the sand are still flat colour.
* Wet sand shines too little by day. Under a low sun it is a milky strip with toothed edges, and the older, narrower one was
  preferred there (3 of 3).
* The pool under the falls does not heave; its foam is a flat layer.
* The sun's glitter seen from above is crumpled foil, not points: it is smaller than a pixel. The light net on the bed comes
  and goes in patches and has one size at every depth.
* Reflections of trees and grass still have jagged edges, and dissolve into dots at the edge of the picture and under the
  far shore of the lake.
* Banks: where water and ground meet there is no crisp line, the water fades out over them. Stones and grass under water are
  paler than they should be.
* From above (15 degrees and steeper) the passage from green to deep blue is still rather a line. From eye height it was one
  too, whatever the water's colour: the engine follows the straight view ray, which off a beach suddenly misses the bed and
  runs on to the plate 48 m down. `_path_scale` now caps the depth at the map's where one looks flat over the water, the bare
  plate is dimmed (`_seen_drop`, "Color Scale Behind Water"), and refraction fades out there, or a dark thread remains.
* Under a low sun the shadows of trees lie on shallow water as on a floor.
* Rapids: foam is flat white without bubbles or thickness and as dense in the open as behind a stone; on the drops it is drawn
  out like feathers. The steps are smooth folds, much alike.
* The bowls of the fountain overflow in smooth glass domes.

## Still open

Not checked one by one in the engine - look here first if something seems wrong:

* **The lake's arms in the water query.** `level.py` adds `water.json` "inlets" with `add_river`; standing
  in the girls' dorm inlet should report water at 30 m (a river body). If the player walks on the bed
  there, the arms did not reach the manager.

* **The lake's black corner.** Under a low sun one still of round 29 had a black corner in front; eight others had not. With the
  terrain's finer distance field the same still is clean, so it was probably the same fault as the stains; not proven.
* **Refraction, pixel animation.** `refraction_method` and `has_pixel_animation` are set by the names Unreal's Python
  gives these properties by its rules. A warning naming one of them in the build log means the name is another.
* **Noise.** `r.Water.SingleLayer.Reflection.Denoising=0`: the denoiser smears the ripples out of every reflection. The
  price is grain: reflections of trees and hills break into specks. It was tried again once the water reported its motion,
  and lost (rounds 23 and 24 below). `...Reflection.ScreenSpaceReconstruction=1` crashes Unreal 5.8 with an assertion.
* **Cloud shadows.** The sun casts them now (`cast_cloud_shadows` in `level.py`,
  `r.Water.SingleLayerWater.SupportCloudShadow`): they darken the land as well, and on water they are computed per
  vertex, so they are coarse beyond the 5 m grid.
* **Sine / cosine nodes.** The wave graph sets their period to 1 and feeds cycles. If the property is ignored
  the waves are off by a factor of 2 pi.
* **Flow direction of rivers.** Assumes the FBX importer flips V. If a river runs uphill, negate `Flow`
  (`M_River` in `palette.py`) or set `BankFlip` to 0 if the bank foam sits mid-stream.
* **Clock.** Buoyancy uses `UWorld::GetTimeSeconds()`, the material its Time node. Read in the engine source they are
  the same clock; not measured.
