# Fab nature and prop packs (local-only)

The island can use stylized Fab assets that are installed on this machine:

- **StyleHex FREE Stylized Forest Sample** - trees, bushes, flowers, grass and
  stones;
- **Stylized PBR Nature** - foliage and rocks;
- **Tropical Garden Lounge** - palms, cypress, tulips, monstera and beach grass;
- **Stylized Vegetation Pack by LuxArt Studios** - trees, bushes, ferns,
  flowers, grass and cattails;
- **College Raimon** - the street lamp and the beach parasol.

They replace the native trees, palms, bushes, ferns, flowers, grass clumps and
rocks, and those two props. Everything else is native: procedural, or curated
CC0 / CC BY assets from Poly Haven and Sketchfab (see
[Docs/FAB_ASSET_AUDIT.md](FAB_ASSET_AUDIT.md)).

These are licensed marketplace packs. They are **not committed** and must never
be redistributed. Every pack is optional, and so is every mesh: what is not
installed is left out of the draw, and a group none of whose variants is
installed keeps its native mesh. A fresh checkout builds and runs without any.

## Install

Close Unreal, then copy the packs from the projects they were added to:

```powershell
python Tools/import_fab_nature.py --dry-run      # what would be copied, and how big it is
python Tools/import_fab_nature.py                # every pack this machine has
python Tools/import_fab_nature.py --pack luxart  # only this one
python Tools/import_fab_nature.py --donor main="D:\Fab\Content"
python Tools/import_fab_nature.py --force        # replace existing copies
```

There are two donor projects, `main` and `authority`; `--help` prints where they
are expected. A pack is copied as a folder, or, if its entry in `PACKS` lists
`meshes`, as those meshes and everything they import. The script refuses a
destination git would track and a copy that would fill the disk. The
destinations are gitignored:

```text
DuelAcademyIsland/Content/StyleHex_Studio/
DuelAcademyIsland/Content/Stylized_PBR_Nature/Foliage/
DuelAcademyIsland/Content/Stylized_PBR_Nature/Rocks/
DuelAcademyIsland/Content/TropicalGardenLounge/Vegetation/
DuelAcademyIsland/Content/TropicalGardenLounge/Misc/
DuelAcademyIsland/Content/CollegeRaimon/
DuelAcademyIsland/Content/Vegetation_Stylized_Pack_ByLuxArtStudios/
```

`DefaultGame.ini` does not list them for cooking. The map refers to every mesh it
uses and the cooker follows those references; nothing loads a Fab asset by a
path at run time. Whole-folder entries shipped the packs' demo content as well.

## Rebuild the island

The swap happens in the **Unreal level build**, not in the Blender layout stage.
`layout.json` and `dressing.json` keep the native names; `duel_academy/level.py`
looks at what is installed and swaps the meshes as it places them. Installing a
pack or editing a table therefore only needs a level rebuild:

```powershell
UnrealEditor-Cmd DuelAcademyIsland.uproject -ExecutePythonScript="C:/dev/GX/DuelAcademyIsland/Content/Python/rebuild_level_cli.py" `
  -unattended -nosplash -nullrhi -NoSourceControl
```

A full **Duel Academy > Build Island** run does the same. The packaging script's
freshness gate treats the map as stale when one of the tables is newer.

## What is replaced

`Tools/dai/fab_nature.py` maps each native name to Fab variants and a target
height. The weights and the relative sizes are in the table there:

| Native asset | Target height | Fab variants |
| --- | ---: | --- |
| `SM_PalmTree_A/B` | 11 / 8 m | Tropical `SM_PlamTree` |
| `SM_BroadTree_A` | 12 m | StyleHex broadleaf 2 and birch 2, PBR common 01, 02, 04-11, LuxArt tree G, H, J |
| `SM_BroadTree_B` | 16 m | StyleHex broadleaf 1/2, PBR common 05, LuxArt tree J |
| `SM_BroadTree_C` | 6 m | StyleHex birch 1/2, PBR common 03, LuxArt tree A, B, D, E, F and a few autumn-coloured I |
| `SM_PineTree_A` | 14 m | PBR pine 1/2 |
| `SM_DeadTree_A` | 9 m | Tropical `SM_Cypress02` (dark; the packs have no leafless tree) |
| `SM_Bush_A/B` | 1.6 / 1.0 m | StyleHex bushes, PBR bush, LuxArt bushes; palm plants on the coast, pine saplings inland |
| `SM_FlowerBush_*` | 0.45 m | StyleHex flower clumps over a tuft of leaves (golden, cream, violet; the red ones are the cream ones dyed); tulips and LuxArt flowers in red and yellow beds |
| `SM_Fern_A` | 0.45 m | PBR fern, LuxArt ferns, monstera |
| `SM_GrassClump_A` | 0.6 m | StyleHex grass, PBR grass/clover, LuxArt grass; beach grass on the coast, cattails on river and lake banks |

`Tools/dai/fab_props.py` covers rocks and props:

| Native asset | Target height | Fab variants |
| --- | ---: | --- |
| `SM_Rock_A/B` | 1.4 / 1.05 m | StyleHex stones, PBR rock R04 |
| `SM_Rock_C` | 5.2 m | PBR rocks R05, S04, S05, S08 (slender ones: the place cleared for it is 3 m wide) |
| `SM_Rock_D` | 3.5 m | StyleHex boulder and stone 3, PBR rocks R01, S03 |
| `SM_CliffRock_A` | 12.6 m | PBR rocks S02, S05, S06, S08, S09 at 1.3-2.2 times their size |
| `SM_VolcanicRock_A` | 3.6 m | PBR rocks R01, R04, R05, S03 in the colour of lava |
| `SM_Pebbles_A` | 0.3 m | StyleHex stones |
| `SM_LampPost` | 4.2 m | College Raimon `SM_ao017_polelight_1_lv1` |
| `SM_BeachUmbrella` | 2.6 m | College Raimon `SM_ao130_nosdw_parasol_lv1` |

How the draw works (`Tools/dai/fab_swap.py`):

- **Which variant** is decided by the position of the plant, with the weights of
  the table. It looks random, a rebuild repeats it, and adding a plant does not
  change the others. A variant can be limited to the `coast` (below 6 m),
  `inland` or a `bank` (the edge of `water.json`'s rivers and of the lake).
- **Flags**: collision, draw distance and shadow are the native group's. A mesh
  that serves groups with different flags gets one scatter actor for each, so
  the pebbles do not take the boulders' collision away.
- **Hand-dressed groups** (`dressing.json`) such as `SM_Fern_A__harbour`, whose
  `mesh` names the native asset, are swapped like the group of that name.
- **Ground**: plants stand with their pivot on the ground, because what the packs
  model below it is root. Rocks end as deep below the native ground line as the
  native rock did (`sink`). The pitch and roll of anything bedded into a slope
  are kept.
- **Collision** is that of the Fab mesh. Placement, NPC clearance and the
  footprint checker still use the native proportions, so a Fab rock should have
  about the footprint of the native one.

### College Raimon

Its meshes are authored with -Y up and need a roll of **+90** degrees; -90 hangs
them below the ground. Five earlier swaps are gone and the native props are
back, because the meshes are something else: `SM_ao336_lv1` (bollard) is a stone
lantern, `SM_ao059_nosdw_lv1` (trash bin) a standing ashtray, `SM_chair01` (beach
chair) a folding steel chair, `SM_ao127_01` (vending machine) a table, and the
Tropical palms used for `SM_Planter` have no pot.

**The provenance of this pack is unclear.** Its file names look like they come
out of a game's data, and its `Documentation` folder is the draft of a Fab
listing. Do not add more of it, and clear up where it comes from before anything
is published with it. Deleting its two lines from `REPLACE` brings back the
native CC lamp (which has more detail) and parasol.

## Colours

The packs' files are never edited. `duel_academy/fab_materials.py` makes
instances in `/Game/DuelAcademy/Materials/Fab` and sets them on the scatter
components:

- StyleHex grass sampled a runtime virtual texture of the ground, which this
  level does not have, and was black. It now uses its own colours, matched to
  the mean of the terrain's grass texture. So does the other grass.
- The Stylized PBR rocks' master lacks **Used with Instanced Static Meshes**. The
  editor sets that flag in memory only, so outside it instanced rocks would fall
  back to the default material. They use this project's `M_DA_PBR` with the
  pack's textures instead. No manual step is needed any more.
- Palms, pines and ferns are lifted out of near-black (the "old" leaves, over half
  of a palm's crown, are green on the palms and straw-coloured in the beach
  grass), the teal broadleaf trees and bushes are green, and the blue-grey stones
  are warmed towards the terrain's rock.
- StyleHex' tree leaves are one colour. The pack's gradient runs over the height of
  the whole component, and a scatter actor spans the island from beach to summit:
  nine trees in ten had the dark bottom colour.
- LuxArt's plants no longer glow at night, and their colour gradient, which covers
  a fixed height above the ground whatever the size of the plant, is off.

If a pack changes and a parameter is missing, the build says so and keeps the
pack's own material.

## Tuning

- **Too big / too small:** the `target` height in `REPLACE`, or the third value
  of a `Use(...)` for one variant (0.5-1.5 is sensible).
- **More or less of a variant:** the second value of its `Use(...)`.
- **A different Fab mesh:** add a row to `ASSETS` and a `Use(...)` to `REPLACE`,
  then run the measuring script. It names every table value that does not match
  the mesh and writes `Saved/fab_nature_bounds.json` and
  `Saved/fab_props_bounds.json`:

  ```powershell
  UnrealEditor-Cmd DuelAcademyIsland.uproject -ExecutePythonScript="C:/dev/GX/Tools/measure_fab_nature.py" `
    -unattended -nosplash -nullrhi -NoSourceControl
  ```

- **Colour:** `LAWN`, `ROCK` and `LAVA_ROCK`, or one entry of `OVERRIDES`, in
  `fab_materials.py`.

Keep an eye on cost: LuxArt's plants have one level of detail and no Nanite, so
they are a minority in the groups with thousands of instances
(`test_the_undergrowth_stays_cheap`). `S_Tree_C` is left out because its trunk
has no collision, `S_Flowers_A-D` because they have more than 9,600 triangles.

## Looked at and left out

- **Asian_Village** (on this machine): lanterns, banners and fences from the
  Unreal Engine 4 days. There is no native group they could replace, so they
  would need new placements, and the onsen already has its own stone lanterns.
- **Tropical bamboo**: bare poles without leaves; `SM_BambooGrass` looks like a
  bundle of dead sticks.
- **PBR pine 3** and the use of the small pines as trees: they are 1.7-2.8 m
  saplings and would have to be blown up five times and more.
- The four groups without a suitable mesh are `SM_Flagpole_*` and
  `SM_DuelDummy`; they stay procedural.

## Free on Fab, worth claiming

**None of these has been downloaded.** Prices are what the listing showed on
2026-12-25. "From Free" is the price of the lowest tier: read the licence and the
tier before claiming. Several listings are marked as not to be used with
generative AI.

Read on 2026-12-26, for the four that would help the island most. All are under
the [Fab Standard License](https://www.fab.com/eula) and say "Allows usage with
AI: Yes". The licence allows changing the assets and shipping them inside a game,
also a commercial one; the files themselves may only be shared with people who
work on the project, so they stay out of git like the other packs. The free
Personal tier is for those who earned at most 100,000 USD with digital content in
the last twelve months, and it gives the same rights as the paid one.

| Listing | Free tier | Download | Note |
| --- | --- | --- | --- |
| Tropical Palm Trees Pack | Personal | `palm_tree_pack.zip`, 119.72 MB (FBX) | five palms, no rating yet |
| Stylized Highmeadow Village | Personal | `highmeadowvillage_fbx.zip`, 7.85 MB (FBX; also an Unreal 5.1-5.8 package) | 70 meshes on one atlas, none over 20,000 triangles, with collision and LODs |
| Free Fishing Harbor Essentials | free for all | complete Unreal 5.8 project, size not shown | listed for macOS only: may not install from the launcher on Windows |
| Free Modular Dock Kit | free for all | complete Unreal 5.8 project, size not shown | listed for macOS only, as above |

| Listing | Price seen | What it would improve |
| --- | --- | --- |
| [Game Animation Sample](https://www.fab.com/listings/880e319a-a59e-4ed2-b268-b32dac7fa016) (Epic Games) | Free | starts, stops and turns to time the cast's own takes against |
| [Fantasy Professions & Locomotion, 116 clips](https://www.fab.com/listings/aab373d1-6b57-46a8-930c-6d5db72d044e) (Kalungis_Arcana) | 0.00 EUR | villagers, stallholders and fishers at work (no AI use) |
| [Smuggler's Cove](https://www.fab.com/listings/a0935013-5959-47c2-97d9-75478ded0e6b) (Poly Haven) | Free | real beach-cliff shapes and a pier; realistic textures, very dense meshes |
| [FREE Stylized Rocks](https://www.fab.com/listings/3edeea52-d490-4ffd-8b51-70376f5ec82d) (StyleHex Studio) | 0.00 EUR | more boulders in the style of the ones here (no AI use) |
| [FREE Stylized Foliage](https://www.fab.com/listings/b494d1c5-8d02-48c4-9038-54bb8970a26f) (StyleHex Studio) | 0.00 EUR | more grass and flowers in the same style; needs the same colour fix (no AI use) |
| [Tropical Palm Trees](https://www.fab.com/listings/4d8330f8-f559-4bf0-b762-faacc7f0f3a2) (ProngeR) | 0.00 EUR | both palm groups share one mesh today; five models, FBX/glTF |
| [Fishing Harbor Essentials](https://www.fab.com/listings/9d59365c-c397-4ba8-9b21-fafa742f7681) and [Modular Dock Kit](https://www.fab.com/listings/ca028968-bc45-4893-bf3f-f4f4e89e22d0) (Whale Development Studios) | 0.00 EUR | pots, buoys and mooring gear for the harbour and Fishers' Cove |
| [Stylized Highmeadow Village](https://www.fab.com/listings/5d47a534-3fb9-4fd9-a1e5-5f1b2cc2be85) (NevyXTech) | 0.00 EUR | stalls, awnings and goods for the village market |
| [ANIMAL VARIETY PACK](https://www.fab.com/listings/2dd7964c-a601-4264-a53d-465dcae1644c) (PROTOFACTOR INC) | 0.00 EUR | a crow, foxes and deer; realistic, needs new actor code (no AI use) |

No good free stylized ocean was found; the island keeps its own water.
