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
| `T_WaveMask` (256²) | R = wave amplitude scale. 1 in deep open water, small in the shallows, in coves and in the harbour basin behind the breakwater, 0 at the edge of the terrain domain (the coarse far sea stays flat). The lake is 1. G = how far the wash runs up the beach: full on an open coast, nothing in coves and in the harbour. Both waters' waves fade to 0 over the last 60 m to where a river joins (`JOIN_CALM_M`). The same bytes are in `water.json` for the C++ side. |
| `T_WaterShore` (2048², RGBA) | R = water depth (0 at the waterline .. 1 at 8 m), G = distance from the shore into the water (1 at 40 m), B = submerged (sea, lake, river, pond), A = wet band (1 at the waterline, 0 four metres up the bank and 1.2 m down under the water: no edge at the waterline) |

`T_WaterShore` drives the shoreline foam, the depth tint of the water, and - in the terrain material - the
caustics under shallow water and the dark wet band along every bank and beach.

## Tileable textures

`Tools/dai/water.py build_textures` (part of the `textures` stage):

| Texture | Content |
|---|---|
| `T_WaterRippleL_N`, `M_N`, `S_N` | waves of 3 - 9 m, 0.9 - 3 m and 0.15 - 0.9 m that run towards +u, on tiles of 40, 13 and 3.5 m, with narrow crests and wide troughs; rms slope 0.25 each |
| `T_WaterDetailN` | (rivers) wind ripples and capillary waves from a Phillips spectrum (two crossing wave trains) |
| `T_WaterFoam` | R foam as a relief with evenly spread values: flooding it up to 1 - c covers a share c, first in patches, then in threads; G lacy foam network, B fine bubbles |
| `T_Caustics` | the light net on a shallow bed: sunlight refracted by a rippled surface and counted where it lands |
| `T_Ripples` | rain-ring data (R ring profile, GB direction, A time offset) for fountain basins and pools |

## Materials

| Master | Palette kind | Used by |
|---|---|---|
| `M_DA_Water` | `water` | sea, lake: Gerstner displacement, analytic normal + three bands of ripples, light through the water, shoreline foam with lapping bands, whitecaps with trails |
| `M_DA_PoolWater` | `pool` | fountain basins, hot springs, interior pools: still water with rain rings and, by day, caustics on the floor |
| `M_DA_River` | `river` | rivers, the creek, the pond: flows along the mesh's UV0.v, foam in the rapids and along the banks |
| `M_DA_Waterfall` | `waterfall` | the falls |
| `M_DA_WaterFlow` | `flow` | fountain sheets, jets and foam |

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
stretches the sun's glitter path and keeps the far sea from being a mirror.

### Foam and wash

* Whitecaps sit where the fold exceeds `CrestStart` x `fold_ref`. The same question asked 0.8 s and 2 s back in time
  gives what the crest has left behind; it lies still, tears into threads and fades.
* One clock, `ShoreSpeed` washes per second (uneven along the coast by `ShoreWobble`), moves the foam bands on the
  water and the wash on the sand (`_swash` in the terrain material): a film of water runs up as the band arrives, with
  foam on its edge, and leaves the sand dark. The beach takes the sea's values, so they cannot drift apart.

## Meshes

* `SM_Ocean` - a 5 m grid over the whole terrain domain wherever there is sea, then rings of doubling cell
  size out to 20 km, stitched 2:1 so the displaced part has no T-junctions.
* `SM_LakeSurface` - a 1.5 m grid over the lake and its arms.
* `SM_River_<Name>` - a 1.5 m grid over each river (a grid cannot fold over itself in a tight bend or a round
  pond the way a ribbon does). UV0 = (metres from the left bank, metres downstream), UV1 = (foam, bank).

## Rivers

`config.RIVERS` lists centre lines and widths only. The terrain stage does the rest (`terrain.py`
`river_profiles`, `carve_rivers`):

* the water level is the highest a river can have - just below the ground along its line, never rising
  downstream - so it pools on flats, runs down slopes as rapids and cuts a gorge only where a ridge is in the way;
* the channel is cut after everything else: a flat bed, banks at about 30 degrees, a low levee where the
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
* `ADAFloatingActor` samples the surface at bow, stern, port and starboard and follows heave, pitch and roll
  through a damped spring - the ferry in the sheltered basin barely moves, a buoy outside it bobs.
* `ADAEmitter` kind `Jet` throws ballistic droplets along a fountain jet's path and splashes where they land;
  `Fireflies` drift along the banks at night.

## Tuning

The look, without touching the island: change `Tools/dai/palette.py`, then

    python Tools/refresh_water.py --look
    UnrealEditor-Cmd DuelAcademyIsland.uproject -ExecutePythonScript="<abs path>/Content/Python/rebuild_water_cli.py"

The first writes the water entries of `materials.json` and nothing else; the second imports the water textures, rebuilds
the seven masters and their instances, waits for the shaders and fails when one does not compile. Numbers can also be
tried on the open instance (`MI_M_Ocean`, ...) and carried back into the palette.
`Tools/build_freshness.py` still calls the content stale afterwards, because `materials.json` is newer than the last
build of all materials: run Build Island before packaging.

| If | then |
|---|---|
| the bed shows too far down / too little | scale `scatter` and `absorb` together (0.7 - 1.5) |
| shallow water lacks turquoise | `shallow_absorb` up (0.6 - 1.3), `shallow_scatter` (1 - 2.5) |
| the surface is too lively / too flat | `wave_strength` (0.6 - 1.4), or `ripples` for one band |
| it glitters too broadly / the far sea is a mirror | `rough_max` (0.25 - 0.45) |
| the glitter flickers | `rough_near` (0.06 - 0.14) |
| too many / too few whitecaps | `crest_start` (0.8 - 1.2), `crest` (0 - 1), `trail` (0 - 1) |
| whitecaps stand in even rows / in too few places | `gusts` (0 - 2.5) |
| whitecaps look like solid patches / are too thin | `streaks` (0 - 1) |
| rapids are too white / too bare | M_River `rapids_cover` (0.5 - 1) |
| crests glow too green against the sun | `crest_glow` (0 - 3) |
| the bed swims too much | `refraction` (0.03 - 0.12), `refraction_max` (0.02 - 0.08) |
| the wash is too busy | `shore_speed` (0.08 - 0.16), M_Terrain `swash_reach` (0.3 - 1), `swash_foam` (0.6 - 1.4) |

Other changes:

* Wave sets: `OCEAN_WAVES` / `LAKE_WAVES` in `Tools/dai/water.py`, then
  `blender --background --factory-startup --python-exit-code 1 --python Tools/refresh_water.py` (rewrites the sets in
  `water.json`, the water textures and G of `T_WaveMask`), `rebuild_water_cli.py` and - the level holds a copy for
  everything that floats - `rebuild_level_cli.py`.
* Calmer or rougher coast: `wave_mask` in the same file, then the terrain stage.
* A new river: add it to `config.RIVERS`, run `terrain meshes layout`. A new arm of the lake: add it to
  `config.LAKE_INLETS`, the same stages.

## Still open

Not checked one by one in the engine - look here first if something seems wrong:

* **The lake's arms in the water query.** `level.py` adds `water.json` "inlets" with `add_river`; standing
  in the girls' dorm inlet should report water at 30 m (a river body). If the player walks on the bed
  there, the arms did not reach the manager.

* **Refraction, pixel animation.** `refraction_method` and `has_pixel_animation` are set by the names Unreal's Python
  gives these properties by its rules. A warning naming one of them in the build log means the name is another.
* **Noise.** `r.Water.SingleLayer.Reflection.Denoising=1` is on because rough water reflects noisily; its cost and its
  smearing have not been looked at.
* **Cloud shadows.** The sun casts them now (`cast_cloud_shadows` in `level.py`,
  `r.Water.SingleLayerWater.SupportCloudShadow`): they darken the land as well, and on water they are computed per
  vertex, so they are coarse beyond the 5 m grid.
* **Sine / cosine nodes.** The wave graph sets their period to 1 and feeds cycles. If the property is ignored
  the waves are off by a factor of 2 pi.
* **Flow direction of rivers.** Assumes the FBX importer flips V. If a river runs uphill, negate `Flow`
  (`M_River` in `palette.py`) or set `BankFlip` to 0 if the bank foam sits mid-stream.
* **Clock.** Buoyancy uses `UWorld::GetTimeSeconds()`, the material its Time node. Read in the engine source they are
  the same clock; not measured.
