# Ground materials and their transitions

Grass, forest floor, sand, wet sand, ash, rock, earth and paving are the eight layers of one terrain
material. Roads, bridge decks and the verges beside them are drawn with that same material, so nowhere on the
island does one ground stop and another begin along a line.

> **Status.** The pipeline half (relief maps, splat maps, road meshes with their vertex colours) is built and
> rendered in Blender, where the preview materials use the same blend. The Unreal half (`M_DA_Terrain`,
> `M_DA_Road`, the vertex-colour import) was written without an engine at hand: the graphs are built and
> evaluated numerically against a stand-in for the `unreal` module
> (`Tools/tests/test_material_transitions.py`), but nothing has been compiled or looked at in Unreal yet. See
> [Not yet verified in the engine](#not-yet-verified-in-the-engine).

| | |
|---|---|
| ![Road rim](renders/road_rim.jpg) | ![Road edge](renders/road_edge.jpg) |
| From above: the stones leave the road one by one | Paving, earth verge, grass - no line between them, no edge on the ribbon |
| ![Road fork](renders/road_fork.jpg) | ![Bridge approach](renders/bridge_approach.jpg) |
| A branch runs into the main road's paving; the verge fills the fork | A stone bridge on an earth path: its paving runs out and breaks up |
| ![Road end](renders/road_end.jpg) | ![Sand and grass](renders/sand_grass.jpg) |
| Where a road ends on open ground | Behind the beach: sand lies in the hollows before it covers the grass |
| ![Rock and forest floor](renders/rock_forest.jpg) | ![Cliff](renders/cliff_rock.jpg) |
| Rock runs out into leaf litter, with no grass between them | A cliff: the rock is projected from the side, not smeared down |

*(Cycles previews with the blend of the Unreal materials. The first six are from before the softer blend
settings, the layer shares and the linear far colours described below.)*

## Layers blend by height

The splat maps (`T_TerrainSplatA/B`, 4096², 75 cm a texel) say how much of each layer a spot has. A plain
cross-fade of two photo textures over a few metres reads as a smear, so every layer also has a relief map
`T_Terrain_<Layer>_H` and takes over from what lies under it by height:

    w' = w + (noise - 0.5) * 4 B w (1 - w)               noise frays the edge, never a pure area
    x  = saturate((2 w' - 1 + (h - h_below) k) / s + 0.5)
    a  = x x (3 - 2 x)                                   eased: no crease where a layer starts or is complete

`w` is the layer's splat weight, `h` its relief at that pixel, `h_below` the relief of what has been blended
so far, `k` the height influence and `s` the softness (`LAYER_BLEND` in
`Content/Python/duel_academy/materials.py`; material parameters `<Layer>BlendHeight` / `<Layer>BlendSoft`).
With `s <= 2 (1 - k)` - enforced when the graph is built - a layer is exactly absent at weight 0 and exactly
complete at weight 1. In between, its own relief decides where it shows first: grass tufts stand out of the
earth, sand lies in the joints between cobbles before it covers them, rock breaks through along its ridges.

The relief maps are not painted. `Tools/dai/textures.py height_from_normal` integrates each layer's normal map
in the frequency domain (Frankot-Chellappa, exact for a tileable texture) and damps the longest undulations so
the blend follows blades, grains and joints rather than metre-wide blotches. They are written by the
`textures` stage.

### Two grounds meet without a third between them

The layers are laid one over the other, grass at the bottom. With the plain splat weights a spot that is half
rock and half forest floor would still let a quarter of the grass through, which drew a bright green line along
every edge between two other grounds. `_layer_shares` turns each weight into its share of what the layers above
it leave, `w / (1 - sum of the weights above)`: where the splat holds no grass, none shows. `w` in the formula
above is that share.

### No step within a texel

The weights themselves are smooth. `terrain.py splat` eases the slope before it decides where rock starts,
keeps every threshold (beach, sea floor, wet sand, rock) a ramp, and runs one small Gaussian (`SPLAT_SOFT`)
over all layers, so they still add up to 1. No weight changes by more than 0.36 from one texel to the next; it
used to be up to 1.0 in tens of thousands of places, which a GPU's bilinear filter draws as rows of diamonds
along cliffs and beaches. Leaf litter runs on up to the rock in the woods, so no crag has a rim of bright grass.

### Cliffs

A terrain texture is projected from above, which smears it down anything steep. The layers in `CLIFF_LAYERS`
(rock) are therefore also projected along world X and Y and mixed by the direction the ground faces (weights
`n^4`, normalised). Level ground gets the projection from above alone. Relief and roughness stay those of the
projection from above. A broad brightness noise, on steep ground only, hides the repeats on a high face.

### Near and far

From 120 m on the layers fade (eased) into `T_TerrainColor`, by 620 m at the latest. That map mixes the
layers' own mean colours in linear light, so the ground keeps its colour while you walk towards it. The means
come from the textures stage: its cache, or else the committed `Data/terrain_layers.json`. (The map used to be
baked with the palette's stand-in colours on a machine without that cache, and woods and volcano changed colour
with distance.) The large-scale brightness variation is applied after the fade and does not change with it.

### The waterline

`T_WaterShore` is a ramp of a few texels: the wet band runs on under the water and fades with depth while the
submerged tone takes over, so ground, wet bank and lake bed meet without a line.

## Texture tiles

`seam_ratio` compares the step across a tile's edge with the steepest line inside the tile; the tests hold every
shipped tile to 1.0 or less. The photo tiles that did not meet themselves (sand, grunge, corrugated sheet, water
ripples, grass, leaves, fabric, the outer joint of paving slabs and roof tiles) are sewn up by `patch_edge`: the best matching strip from inside the tile is laid over the edge along
a path of least difference. Which tiles, how wide and how soft: `"patch"` in `Tools/thirdparty/registry/`.
`level` takes the broad light and dark blotches out of the photos, which would otherwise show the repeat.

## Round surfaces

Meshes get box-projected UVs, which switch axis at 45 degrees: a tower had four vertical cuts in its plaster.
`MeshBuilder.wrap_uv` unrolls smooth grids that have a detail texture instead. Round a ring the length is
stretched to a whole number of repeats; domes and boulders with a texture without courses are laid out from
their top; courses keep the height they have on the flat wall beside them. Things thinner than about half a
repeat, untextured ones and flat ones keep the box projection.

Roof slopes are laid out in their own plane (`MeshBuilder.roof_uvs`). From above, tiles on a slope to the east
or west ran across it, at right angles to those on the next slope, and were stretched. Now they run down every
slope, unstretched, and the courses of slopes of one pitch meet at the hips. The UVs are part of a mesh's signature, so the
layout stage re-exports just the meshes that have such surfaces.

## Roads are the terrain

A splat texel cannot hold the edge of a road, so paved roads have a ribbon mesh (`SM_Road_<id>`). It used to
carry its own paving material on top of paving painted into the splat; the two never quite matched, and the
ribbon ended in a hard line. Now:

* **`M_DA_Road`** is the terrain's surface function looked up by world position, with the terrain's own
  Paving layer laid over it by the mesh's vertex colour (R = coverage) - through the very same height blend.
  At coverage 0 it returns what `M_DA_Terrain` returns at that spot (colour, roughness, normal, the far tint,
  the wet band along a bank); at coverage 1 what paved ground returns. The layer normals are applied in the
  terrain's tangent frame (world +X, the direction v grows in) rebuilt on the mesh's own normal, so a ribbon
  or a rotated bridge deck is lit like the ground.
* **The ribbon has a rim** (`Layout.ribbon_sections`): seven vertices across, the outer two at coverage 0 and
  1.5 cm *under* the ground, the rest fully paved 6 cm up. Over the outer 45 cm the stones thin out one by
  one into whatever the ground is there, and the surface dips into the terrain while it is still drawn as
  that terrain - the ribbon has no edge to see, no step and no shadow line. Extra sections go in wherever the
  ground bends between two of them, so the edge stays in the ground along its whole length. An end on the
  ground closes with the same rim; an end at a bridge stays paved across (the deck is paved edge to edge); an
  end on another road runs on over that road's rim and stops inside its paving. A branch that stops at the
  kerb of the main road is carried straight on until it is inside (`Layout.ribbon_line`).
* **The splat paints the road's bed, not its stone** (`terrain.py splat`): bare earth under the ribbon and a
  ragged verge beside it - a metre and a half wide here, gone there, where the grass reaches the stones.
  Stone -> earth -> grass, each step a height blend. On a plaza the ground under the rim is paving, so the
  road simply merges into it.
* **Bridge decks** of the stone bridges use the same material (palette `M_RoadPaving`, kind `road`), without
  vertex colours - paved all over, the same stone at the same scale as the ribbon that runs onto them (the
  threshold strips that used to mark the joint are gone). Where a stone bridge carries an earth path, the
  terrain's paving runs out a few metres onto the approaches and breaks up there.
* `T_TerrainColor` (the far-distance tint and the minimap) still shows the roads as paved; ground and ribbon
  share that lookup, so they fade to the same colour with distance.
* **Footpaths** use the same material with a second channel: vertex colour green lays the terrain's *Dirt*
  layer (trodden earth) the way red lays its paving (`earth = G - R`, so white meshes and the grey road
  ribbons carry none). `Tools/dai/strips.py` drapes such a strip on the ground - middle 3 cm up, both edges
  1.5 cm under it at coverage 0 - and the village module lays one from every door to the lane
  (see [World/ALIGNMENT_AUDIT.md](World/ALIGNMENT_AUDIT.md#every-door-is-joined-to-a-road)).

## Where things are

| What | Where |
|---|---|
| Relief maps | `Tools/dai/textures.py` `height_from_normal`, `build_layer_heights` |
| Road bed / verge, bridge approaches, colour map | `Tools/dai/terrain.py` `splat`, `colour_map` |
| Ribbon rim, junction and bridge ends | `Tools/dai/layout.py` `ribbon_line`, `road_runs`, `ribbon_sections`, `road_ribbon` |
| Vertex colours on meshes | `Tools/dai/geo.py` `MeshBuilder.cquad` / `colors` |
| Footpath strips | `Tools/dai/strips.py`, `Tools/dai/assets/village.py` `Village.footpaths` |
| Seams in tiles | `Tools/dai/textures.py` `close_seams`, `patch_edge`, `level`, `seam_ratio` |
| UVs of round surfaces, roof slopes | `Tools/dai/geo.py` `MeshBuilder.wrap_uv`, `roof_uvs` |
| Masters | `materials.py` `_height_blend`, `_cliff_layer`, `_terrain_surface`, `_terrain_finish`, `build_terrain`, `build_road` |
| Blender preview of both | `Tools/dai/render.py` `_terrain_material` |
| Checks | `Tools/tests/test_material_transitions.py`, `Tools/alignment_check.py` (ribbon rim, ends) |

## Tuning

* How sharply a layer takes over: `LAYER_BLEND` (and the same table in `render.py` for the previews), or the
  `<Layer>BlendHeight` / `<Layer>BlendSoft` parameters on `MI_M_Terrain` and `MI_M_RoadPaving`.
* How ragged the edges are: `BLEND_NOISE`.
* Width of the paving's edge strip: `Layout.RIBBON_RIM`; the verge: `bed` in `terrain.py splat`.
* After changing the splat: `python Tools/build_island.py terrain layout`, then rebuild materials and level in
  the editor.

## Not yet verified in the engine

* **Vertex colours through the FBX import.** `importer.py` sets `vertex_color_import_option` to `REPLACE`. If
  the colours do not arrive, every ribbon is paved to its very edge and ends in a line again (a mesh without
  colours is white = fully paved). Check `SM_Road_main_road` with the vertex-colour view mode.
* **`M_DA_Road` outputs a world-space normal** (`tangent_space_normal = False`), built with `VertexNormalWS`
  and a `CrossProduct` node. If the roads are lit differently from the ground beside them, this is the place.
* **The world-position lookup** assumes the terrain's UVs run with world X and Y the way the water materials'
  island maps do (`MirrorY` is set on the instance for a mirrored level). A road showing the wrong ground
  under its rim means that mapping is off.
* **Fifteen more texture samples** in the terrain material than before the height blend (eight relief maps, two
  noise lookups, five for the cliffs). They use the shared wrap sampler like the layer textures before them,
  so the sampler limit should not be reached - but the shader cost of the terrain has not been measured. If it
  is too much, empty `CLIFF_LAYERS`.
* **The side projections** use `VertexNormalWS` and the world position in the terrain material too, and
  `MirrorY` on its instance for a mirrored level. Rock lit from the wrong side on cliffs means that frame is off.
