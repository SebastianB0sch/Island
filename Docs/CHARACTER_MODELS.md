# Character models

The cast is built in layers:

1. **VRoid bases with per-slot looks** (default): the official VRoid sample avatars supply the face, body,
   facial rig and outfit; `Tools/dai/anime/looks.py` gives each cast slot its own hair restyle, colours, face
   shape, expression and height. The samples' embedded terms allow modification, redistribution and commercial
   use without credit (`Tools/thirdparty/vroid/*/SOURCE.txt` records the evidence).
2. **The atelier** (`Tools/dai/anime/atelier`): the project's own generator, used for any slot whose base model
   is not installed. Fully owned, but simpler surfaces than the sculpted bases.
3. **Artist-made models**: any slot can be replaced by a model you made, commissioned or licensed
   (`cast_models` in the registry, below).

## The house style

The drawn look the cast follows is that of the *Yu-Gi-Oh! GX* era: heads you can tell apart by their outline, hair as a
few big folded blades with flat tones and a jagged highlight, long wedge faces with heavy angular brows, and stiff winged
collars on short jackets or long coats. It is one system, so everybody belongs to the same drawing:

* **Hair** (`atelier/shards.py`, `atelier/sculpts.py`): thirteen named heads plus a parametric `cut` for the
  background cast. Syrus is a wide triangle, Jaden a two-tone cap with flicks, Chazz a bent blade before a fan of
  spikes, Zane folded temples and a long mane, Bastion swept back.
* **Faces** (`facepaint.py`, `looks.FACES`): taller eyes, a plain slanted lash corner on the boys, brows as solid
  shapes that stay in front of the skin, a small wedge nose, a narrow chin, and a dark open mouth with teeth.
* **Uniforms** (`looks.uniform`, `looks.uniform_f`): one academy uniform in three cuts (open, short, long) and the
  girls' version, in the dorm colours. Shorts are added under every skirt (`looks.UNDER_SHORTS`).

![Before and now](renders/cast_before_after.jpg)

`Tools/cast_turnaround.py` renders a character from every side; `Tools/style_check.py` compares the shots with the
reference portraits. Result of the six characters that have one, mean distance to the drawing (lower is closer), seen from
the front and turned by 35 degrees (`--view`; the drawings are three-quarter views):

| | before, front | now, front | before, 35 | now, 35 |
|---|---|---|---|---|
| Hair colour (CIE76 dE) | 18.9 | 7.7 | 18.5 | 8.8 |
| Skin colour (dE) | 11.0 | 7.4 | 10.8 | 7.5 |
| Flatness of the hair's tones (Lab) | 1.31 | 1.17 | 1.11 | 1.19 |
| Solidity of the outline | 0.106 | 0.103 | 0.180 | 0.162 |
| Corner count of the outline | 3.8 | 5.0 | 4.5 | 3.7 |

Syrus' hair is 1.58 times as wide at the jaw as near the crown in the drawing; it was 1.17 and is now 1.90. The corner count
is mixed: it counts wind-blown points of cropped action poses against models that stand still. Judge the shapes by eye.

`Tools/hair_check.py` covers these heads. `Tools/fit_check.py` measures the clothes: every
outfit shares one `_Cloth` slot, which counts as one layer over the skin and over the skin's ink line.

**Skin through the clothes.** The skin left under a glove, a hem or an ankle had bone weights of its own, so in a stride it
came out through the cloth. `fitcheck.settle_skin` (called by `models.build_model`) plays every second frame of every
authored take and does two things. Skin that lies close under cloth that stays put on it, further in than anyone can look,
is deleted (`drop_hidden`: some 200 faces on the hero and the heroine each). At the edges, the corners of every face that
still comes through get the weights of the cloth over them and go 3 mm under it; skin in view never moves. A face that then
still cuts through while its corners never do is removed (the skin inside a boot shaft). Over 15
characters, at rest and in ten takes (the check samples a few frames of each, at the vertices and between them, and what
is through already at rest counts):

| | before | now | limit |
|---|---|---|---|
| Points through the cloth, all poses added up | 6712 | 755 | |
| Most in one pose | 116 | 50 | 12 of skin or of ink |
| Deepest | 13.1 mm | 8.3 mm | 4 mm |
| Poses over the limit (of 165) | 135 | 11 | |

Fourteen of the fifteen pass `fit_check.py`. Alexis fails in every pose, with 390 of the 755 points: at the edge of her
sleeveless armhole the shoulder does come over the cloth, by up to 8.3 mm, partly in view and partly between her two layers.
In pictures it reads as the arm; her hair hides a ragged edge and a small gap at the back of the shoulder. The cause is the
cut: a sleeveless top is a closed shell and the arm goes through its side. Tried and dropped: letting the hem follow the skin
(at best 160 of 225 points stayed, with the cloth moved by 23 mm), cutting the wall away inside the arm (377-396 points),
a narrow band round the arm (391, and slivers of it show). Short sleeves (`sleeves="cap"` for her in `looks.py`) do help: 19
points, two poses over the limit, the edge covered. She is drawn sleeveless and stays so (decided 2026-12-26): her failure in `fit_check.py` is accepted. In a blind comparison of the 27 pairs of pictures that changed
most, three reviewers (AI agents, not people) gave 69 votes to the new clothes, none to the old, 12 to neither. (After
that only faces inside the clothes were removed, a few per character: the pictures stayed the same to the eye.)

Three traps. A first version won on seven characters and made the gloves of the hero and the heroine worse while the check
read 0: it looked at vertices only, and it took the inner wall of a double-walled glove for its outside.
`wardrobe._mark_lining` marks those walls (face attribute `lining`), told by the skin's own normal: by position, cloth that
lies a little under the skin was marked too. The second version left out whatever was through the cloth at rest already,
which was the ink at the glove's edge. And a close-up camera needs a small `clip_start` (`blend.camera` sets 0.5 m), or it
cuts shoes open.

What the check does not see: parts of an outfit going through each other (a stocking through a boot, a shaft through a
shoe), since they share the slot; open edges of the outfit, which it leaves out because every button has some; and folds,
which it counts but does not judge. Look at `cast_turnaround.py --state Run` / `Sit` for those. Binding the boot shafts to
the shoe was tried and dropped: better in the numbers, a visible gap on the heroine's instep.

**Against the leading action games** (Wuthering Waves is the bar we look at): the studio publishes no mesh or texture
figures, so quality was judged blind. In seven rounds fresh reviewers (AI agents, not people) got two unlabelled sheets of
the same eight characters - the cast before the rework and the current one, order swapped between them - next to the drawn
and the game references, and always the same questions. The seventh round had four reviewers, with the game at 10:

| mean of four reviewers | before | now |
|---|---|---|
| Hair modelling | 3.8 | 4.9 |
| Face | 4.3 | 4.8 |
| Clothing construction and layering | 3.0 | 5.1 |
| Material separation | 2.5 | 4.6 |
| Accessories | 2.5 | 5.1 |
| Silhouette | 3.0 | 5.0 |
| **Mean** | **3.2** | **4.9** |

| closer to the game's quality? | reviewers | "much" | "slightly" | tie |
|---|---|---|---|---|
| rounds 1-4 | 8 | 0 | 7 | 1 |
| round 5 | 2 | 2 | 0 | 0 |
| round 6 (shoulder guards, capes, chains) | 4 | 4 | 0 | 0 |
| round 7 (faces, Bastion's hair) | 4 | 3 | 1 | 0 |

All eighteen reviews called the new cast *much* closer to the drawn style. The biggest gains are in clothes, materials, accessories and
silhouette; hair gains about one point and faces half a point. It is a clear step and not parity: about half the reference, and
where a reviewer scored the hero and the heroine separately they were only slightly ahead. What they still see: little lid, lash and
lip depth; long hair in heavy ropes; plain trouser legs; one kit of plates, belts, pouches and boots recoloured from character
to character; and the one-piece white yoke with its button tab, as drawn on Jaden, Syrus and Bastion, made as ordinary lapels. The
faces are where a sculptor's hand would show most (see artist-made models, below).

### Gear and materials

* **Kits** (`looks.KIT`, `looks.geared`): every named character has its own set of boots, belts, straps, pouches, bracers,
  gloves, knee pads, stripes, crest and hanging strap ends on top of the uniform, and signature pieces: shoulder guards of
  overlapping plates (`guard`, seated on the sleeve as it was cut), waist capes on the hem chains (`cape`), slung belt chains
  (`chain`) and the size of the winged collar (`wing`). Parts painted alike share one tile of the garment atlas.
* **Material response** (`cel.GLOSS`): the garment atlas carries a gloss code in its alpha channel
  (`alpha = 1 - 0.85 * gloss`): 0 cloth, 0.25 satin, 0.5 leather, 1 metal. Leather and metal get a hard-edged highlight that
  moves with the light and the eye, metal also mirrors sky and ground. The previews (`build._cel_nodes`) and Unreal
  (`materials.build_cel`, parameter `Gloss`) use the same numbers; `Tools/tests/test_cel_materials.py` compares them and
  evaluates the Unreal graph without the engine.
* **Skin tones** (`facepaint.SKIN_TONES`, `skin_tone=` in a look): body and face sheets follow it; Bastion is tanned as drawn.
* **Faces** (`looks.FACES`): besides the shape of eyes, jaw and chin every character has their own mouth (`smile`, `smirk`
  move the lips in the mesh and in the paint, `mouth_w`, `lips`, `lip_full`) and brows (`brow_w`, `slant`).
  The lower lid is drawn on the skin along the eye's real edge; irises glow in a second hue inside a heavy rim.
  `seal_lips` closes the gap the bases leave between the lips, so no teeth show through a shut mouth.
* **Hair** (`atelier/shards.py`): blades that stand far off the head (`SPIKE`) bend, thin out and split into several points;
  slender locks are combed over the broad blades, and blades that do not start at the crown get
  root locks (`roots=False` opts out, for hair that grows out of a hairline).

### What it costs

Measured on the exported meshes (LOD 0, ink outline included); "moving" is the share of vertices that follow a spring chain:

| | hair tris, before | now | all tris, before | now | spring bones, before | now | moving, before | now |
|---|---|---|---|---|---|---|---|---|
| Jaden | 20k | 122k | 140k | 366k | 15 | 35 | 1 % | 22 % |
| Syrus | 14k | 143k | 124k | 402k | 0 | 21 | 0 % | 22 % |
| Chazz | 21k | 83k | 151k | 313k | 41 | 46 | 14 % | 23 % |
| Alexis | 19k | 164k | 131k | 458k | 52 | 86 | 15 % | 50 % |
| Bastion | 12k | 19k | 122k | 163k | 0 | 9 | 0 % | 2 % |
| Zane | 25k | 120k | 147k | 382k | 18 | 75 | 6 % | 28 % |
| Hero | 35k | 147k | 264k | 502k | 36 | 45 | 8 % | 22 % |
| Heroine | 54k | 216k | 292k | 633k | 81 | 89 | 20 % | 36 % |

More triangles are not quality by themselves, and they are paid for close up only: `importer.CAST_LODS` keeps 22 / 8 / 3 % for
LOD 1-3, so a student across the room costs about what they did before. The frame time has not been measured in Unreal.

A look (`looks.look`) names its base (`vroid_a` / `vroid_b` for girls, `vroid_c` for boys), a hair sculpt
(`atelier/sculpts.py`), hair and iris colours, `face_shape`, `expression` and the garments it wears
(`looks.WEAR`). What the build then does to the base, in order:

| Step | Module | What it does |
|---|---|---|
| Proportions | `physique.py` | longer slimmer legs and arms, narrower feet, broader boys' shoulders, thinner soles - warps mesh and rest pose together (the head grows by about a tenth), so the takes and spring chains still fit |
| Face | `facepaint.py` | larger eyes and a small chin as one warp of mesh and morphs, one subdivision step, then painted irises, lashes, lids, nose, lips, blush and the fringe's own shadow on the forehead. `looks.FACES` gives every slot its own eye size and slope, brows, nose, jaw and chin |
| Clothes | `wardrobe.py`, `atelier/outfit.py`, `atelier/folds.py` | dense shells with modelled and painted folds, tailoring, metal and leather finishes |
| Shoes | `footwear.py` | loafers, derbies, high-top sneakers or boots built on the measured foot, with soles, heels, straps and laces; the base model's shoes are removed. `footwear` in a look overrides kind and colours |
| Hair | `clumphair.py`, `atelier/hair.py` | large folded blades, a flat painted sheet with a jagged highlight, spring chains on what hangs or stands clear of the head |

`looks.STANCE` picks how a slot stands from `gait.STANCES` (hand on the hip, arms crossed, hands behind the back ...):
the build exports it as `A_Anime_<Name>_Idle`, which `UDAAvatarComponent` plays instead of the group's idle.
`hands.py` poses the fingers of every take (relaxed, loose fists in the run, gripping, resting on the hip ...).

`looks.BASE_HEIGHT` is the height of each *reshaped* base; it gives the slot's runtime scale. The protagonists'
scales are repeated in `DAStudentCharacter.h` (`HeroScale`, `HeroineScale`): the test suite compares them.

Every look gets the same face paint, whether or not it has a hand-written design (`bespoke.default_design`,
`bespoke.repaint_for`): layered irises with a limbal ring and two catch-lights, an inked lash line (lighter on the
boys) and brows toned from the hair colour. The boys' base also has its soft painted nose smudge replaced by a
small crisp wedge of shade (`models.anime_nose`). Hair sheets carry a streaked "angel ring" highlight, a shade
tone under it and a few fine strands (`atelier/paint.py`).

Models from other games are not an option: they are those studios' property.

## The protagonists (`hero`, `heroine`)

The player character is not a preset look: both protagonists are original *bespoke* designs, written lock by
lock and garment by garment as data in `Tools/dai/anime/hero.py` and built by the template engine
`Tools/dai/anime/bespoke.py` - the template every future character at this level starts from (see
[BESPOKE_CHARACTERS.md](BESPOKE_CHARACTERS.md) for the workflow, the data format and the learnings). The hero
(`SK_Anime_Hero`, boys' base, `cast.PLAYER`) and the heroine (`SK_Anime_Heroine`, girls' base,
`cast.PLAYER_FEMALE`) are a pair; the profile's gender picks one in game (`ADAStudentCharacter::BeginPlay`). The
generic students keep `student_m1` / `f1` / `f2`, so the background students never wear the protagonists' looks.

| Part | What is bespoke |
|---|---|
| Hair | sculpted blade by blade (`sculpts.comet`, `sculpts.nova`): the hero's one-sided sweep, the heroine's long layered cut with copper locks at the ears; blue-black, double geometric resolution (`res=2`), spring chains |
| Face | `bespoke.repaint_for()` replaces the base face's sheets while they are packed into the face-parts atlas: a layered amber iris (copper-ringed with an extra sparkle on the heroine), catch-lights, an inked lash line, brows in the hair colour; jaw / chin, resting expression, gold hoop earrings |
| Outfit | a dorm-tinted academy coat with one sleeve (mirrored between the two), a cut-away hem with long tails, a gold card-suit border, a copper lining edge, an ink-rimmed crest and a tailcoat vent at the back - draped
plumb from the shoulder blades and fitted over everything worn under it (`drape`, `clear`) - over a fitted black high-collar top; a leather strap over the shoulder with a buckle and a card pouch, a belt stack, a thigh strap, fingerless gloves, knee boots with buckles and an armoured duel-disk bracer on the bare forearm. The hero wears tapered trousers, the heroine a pleated skirt and thigh-highs |

![The protagonists](renders/protagonists.jpg)

Both coats keep the `JacketTint` slot, so the dorm switch still recolours them; the hair has no tint slot. In
Unreal the player's avatar asks for `SK_Anime_Hero` / `SK_Anime_Heroine` (with skeleton group `VroidC` /
`VroidA` and the cast scale) and falls back to `SK_Anime_StudentM1` / `SK_Anime_StudentF1`
(`UDAAvatarComponent::FallbackCastMesh`) until the new meshes are imported. The choice is made once, at
BeginPlay: a gender set later (character creation) takes effect on the next level load.

## Atelier designs

A design (`atelier/designs.py`) is a dict of parameters:

| Key | Meaning |
|---|---|
| `female`, `build`, `bust`, `skin` | body table, stockiness, skin colour |
| `head` | `{jaw, chin, cheek, face_w, cranium}` multipliers on the skull rings |
| `eyes` | eye shape overrides (`paint.EYE`): size, tilt, lash, wing, iris size. Presets: `F_ROUND`, `F_GENTLE`, `F_SHARP`, `F_SLEEPY`, `F_BRIGHT`, `M_SOFT`, `M_SHARP`, `M_ROUND`, `M_NARROW` |
| `iris`, `iris2`, `brows`, `mouth`, `blush`, `lips`, `mole` | face paint and decals |
| `expression` | resting expression as a mix of the facial morphs, e.g. `{"Fun": 0.4, "BrowAngry": 0.3}` |
| `hair` | `{color, color2, style}`; `style` is a dict of sections (`fringe`, `sides`, `back`, `spikes`, `tails`, `ahoge`), see `HAIR` for the presets |
| `outfit` | `[(garment, params)]` in wearing order; garments are listed in `outfit.GARMENTS`, plus `hairband`, `glasses`, `hairbow` |
| `tint` | generic students: `["jacket", "hair"]` parts Unreal recolours per dorm / NPC |

`Tools/dai/anime/cast.py` maps each cast slot (name, dorm, height, dialogue, spawn marker) to a design.

```
python Tools/build_island.py cast                    # build and export the whole cast
python Tools/preview_anime.py jaden alexis           # Cycles lineup of two slots
python Tools/preview_anime.py alexis --portrait      # close-up
```

What a build produces per character: `SK_Anime_<Design>.fbx` on the shared `Cast` skeleton, a face sheet,
a hair sheet and a cloth atlas under `SourceAssets/Textures/Characters/<Design>/`, and its entry in
`SourceAssets/Data/cast.json`. A character is about 160-460k triangles (LOD 0, ink outline included; the protagonists 500-635k) and 8-10 materials.

## Proportions

The body and face proportions are fitted to measurements of reference anime figures (the VRoid sample
avatars), taken with `Tools/measure_character.py`. Only numbers are used: no reference geometry or texture
is in the cast, and the reference files are not in the repository.

| Proportion | Reference | Atelier |
|---|---|---|
| Hip height / body height | 0.56 | 0.53 (was 0.51) |
| Shoulder joint half-width at 1.70 m | 0.09-0.13 m | 0.125 m (was 0.175 m) |
| Heads tall, girls / boys | 6.9 / 7.6 | 7.0 / 7.5 |
| Female waist half-width | 0.08 m | 0.088 m (was 0.108 m) |
| Cheek half-width / head height | 0.42 | 0.41 (was 0.38), with a sharper chin |
| Eye size | iris height 0.15 of the head | eyes enlarged about 15 % |

Parts are modelled in the skeleton's design space and warped to these proportions when a character is
assembled (`atelier/build.py`: `warp`, `HEAD_SCALE`, `LEG_STRETCH`, `SHOULDER_IN`); the limb and torso
tables are in `atelier/body.py`, the face rings in `atelier/head.py`. To fit against another reference,
export it to VRM / glTF / FBX, run the measuring script and adjust those values.

## Replacing a slot with an artist-made model

1. Put the model in `Tools/thirdparty/<pack>/<asset>/` with a `SOURCE.txt` (author, licence, source URL).
2. Register it in `Tools/thirdparty/registry/anime.json`:

   ```json
   "anime_models": { "my_hero": { "file": "mypack/hero/hero.vrm", "female": false, "height": 1.72 } },
   "cast_models":  { "jaden": "my_hero" }
   ```

   `height` is the model's crown height in metres (without hair); it turns the slot's height in cm into
   the runtime scale. A `cast_models` key is a cast slot id or an atelier design key.
3. `python Tools/build_island.py cast`.

The model keeps its own face, hair, outfit and textures. The import (`Tools/dai/anime/models.py`):

* renames the humanoid bones to the UE5 Mannequin scheme. VRM 0.x / 1.0 humanoid maps are read from the
  file; Mixamo and `J_Bip_*` names are recognised otherwise. Required: hips, spine, head, upper and lower
  arms, upper and lower legs, feet.
* gives every material the cast's cel class (skin, face, hair, cloth or flat) from its name, and adds the
  ink outline.
* bakes the cast's takes onto the model's own proportions. Models on a different skeleton form their own
  skeleton group, with their own `A_Anime_<Group>_<State>` takes.

For the runtime features to work the model needs:

| Feature | What the model must have |
|---|---|
| Blinking, lip-sync, emotions | blendshapes for `Blink`, `Blink_L/R`, `A I U E O`, `Joy`, `Angry`, `Sorrow`, `Surprised`, `Fun` (also `EyeJoy`, `BrowAngry`, `BrowSorrow`). VRoid `Fcl_*`, VRM expression names, ARKit `eyeBlinkLeft/Right` and the plain names are mapped (`models.MORPH_ALIASES`). Missing ones are skipped. |
| Hair springs | hair bones under the head whose names contain `Hair` (`_Long` in the name selects the heavier long-hair spring) |
| Skirt / coat springs | bone chains named `skirt_*` / `coattail_*`, or containing `CoatSkirt` |
| Cel classes | material names containing `hair`, `skin`, `face`, or eye / brow / lash / mouth keywords for the flat class (`Tools/dai/anime/cel.py`) |

Check that the model's licence allows redistribution before committing it; otherwise keep it out of git
and register it only on your machine.

## Status of the artist path

The import code is the pipeline's earlier base-model path, kept for this purpose. It was exercised on VRM
0.x humanoids. Other sources (VRM 1.0, Mixamo FBX) share the same code but have not been run against a real
file in this repository, since none is checked in. Expect to adjust material names or the morph alias table
for a new source.
