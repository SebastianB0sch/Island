"""The boards of the 100 timed duels, written around the original solutions.

The original game's solutions are documented (``Content/Data/Canon/puzzles.json``); its starting boards are not.
Each board below is written so that the documented line wins it: the engine plays the line, and the opponent's
Life Points are exactly the damage it does.  ``generate_puzzles.py`` turns this file into the JSON.

A side is written as ``zone: cards``.  A monster is face-up in Attack Position unless it says ``/d`` (Defense
Position) or ``/s`` (Set); ``/owned`` means the other duelist owns it and ``/special`` that it was Special
Summoned.  A Spell or Trap is Set unless it says ``/up``; ``/up@0`` attaches it to the monster in zone 0.
``x3`` after a name repeats it.  The top card of a Deck comes first.

A step is ``action card``.  ``<`` names Tributes, ``->`` the attack target, and every ``?`` answers one question
the step raises: card names (``foe:`` for the opponent's copy) or part of a button's text after ``=``.
"""

from __future__ import annotations

from typing import NamedTuple


class Board(NamedTuple):
    title: str
    lp: int
    foe_lp: int
    me: str
    foe: str
    line: str
    # What the board changes about the documented line, if anything.
    note: str = ""


BOARDS: dict[str, Board] = {}


def P(number: int, title: str, lp: int, foe_lp: int, me: str, foe: str, line: str, note: str = "") -> None:
    BOARDS[f"P{number:03d}"] = Board(title, lp, foe_lp, me, foe, line, note)


# --- Level 1 ---------------------------------------------------------------
P(1, "The Forbidden Ally", 2000, 2600,
  "hand: Autonomous Action Unit, Piranha Army, Kuriboh",
  "graveyard: Exodia the Forbidden One, Skull Servant",
  "spell Autonomous Action Unit ? foe:Exodia the Forbidden One; summon Piranha Army; attack Exodia the Forbidden One; attack Piranha Army")
P(2, "Dust to Dust", 2000, 5100,
  "hand: Gilasaurus, Dark Dust Spirit, Autonomous Action Unit",
  "field: Summoned Skull; graveyard: Invader of Darkness",
  "special Gilasaurus; summon Dark Dust Spirit < Gilasaurus; spell Autonomous Action Unit ? foe:Invader of Darkness; attack Dark Dust Spirit; attack Invader of Darkness")
P(3, "No More Orders", 1000, 5800,
  "hand: Piranha Army, Snatch Steal; spells: Royal Surrender",
  "field: Master of Oz; spells: Imperial Order",
  "summon Piranha Army; spell Snatch Steal ? foe:Master of Oz; attack Piranha Army ? Royal Surrender; attack Master of Oz")
P(4, "A Thousand Eyes", 2000, 1100,
  "hand: Magical Scientist, Fusion Weapon; extra: Thousand-Eyes Restrict",
  "field: The Fiend Megacyber, Spell Canceller",
  "summon Magical Scientist; effect Magical Scientist; effect Thousand-Eyes Restrict ? foe:Spell Canceller; spell Fusion Weapon ? Thousand-Eyes Restrict; attack Thousand-Eyes Restrict -> The Fiend Megacyber")
P(5, "Reloading", 1000, 1000,
  "hand: Gearfried the Iron Knight; spells: Call of the Haunted; graveyard: Cannon Soldier",
  "field: Blue-Eyes White Dragon",
  "trap Call of the Haunted ? Cannon Soldier; summon Gearfried the Iron Knight; effect Cannon Soldier ? Gearfried the Iron Knight; effect Cannon Soldier ? Cannon Soldier")
P(6, "Evolution of a Lizard", 1000, 900,
  "hand: Marauding Captain, Granadora, Ultra Evolution Pill, Dark Driceratops",
  "field: Gravekeeper's Spy, The Portrait's Secret/d",
  "summon Marauding Captain ? Granadora; spell Ultra Evolution Pill ? Granadora ? Dark Driceratops; attack Marauding Captain -> Gravekeeper's Spy; attack Dark Driceratops -> The Portrait's Secret")
P(7, "Stolen Evolution", 1000, 2850,
  "hand: Book of Taiyou, Change of Heart, Ultra Evolution Pill, Dark Driceratops, Man-Eater Bug",
  "field: Balloon Lizard/s",
  "spell Book of Taiyou ? foe:Balloon Lizard; spell Change of Heart ? foe:Balloon Lizard; spell Ultra Evolution Pill ? Balloon Lizard ? Dark Driceratops; summon Man-Eater Bug; attack Dark Driceratops; attack Man-Eater Bug")
P(8, "Moonlit Silence", 1000, 3000,
  "hand: Tsukuyomi, Tribute to the Doomed, Lightning Vortex; field: Gemini Elf",
  "field: Spell Canceller",
  "summon Tsukuyomi ? foe:Spell Canceller; spell Tribute to the Doomed ? Lightning Vortex ? foe:Spell Canceller; attack Tsukuyomi; attack Gemini Elf")
P(9, "The Trap Eater", 1000, 2400,
  "hand: Jinzo, Back to Square One, Skull Servant; field: Blue-Eyes White Dragon",
  "field: Master of Oz; spells: Mirror Force, Ring of Destruction",
  "summon Jinzo < Blue-Eyes White Dragon; spell Back to Square One ? Skull Servant ? foe:Master of Oz; attack Jinzo")
P(10, "Four Thousand Four Hundred", 1000, 4400,
  "hand: Summoned Skull, Axe of Despair, Mystic Plasma Zone, Tribute to the Doomed, Dark Hole; field: Dark Driceratops; spells: Magical Explosion",
  "field: Marshmallon/d",
  "summon Summoned Skull < Dark Driceratops; spell Axe of Despair ? Summoned Skull; spell Mystic Plasma Zone; spell Tribute to the Doomed ? Dark Hole ? foe:Marshmallon; trap Magical Explosion; attack Summoned Skull")
P(11, "A Small Tragedy", 1100, 1900,
  "field: Kangaroo Champ, Gemini Elf; spells: Tragedy",
  "field: Kycoo the Ghost Destroyer, Millennium Shield/d",
  "attack Kangaroo Champ -> Kycoo the Ghost Destroyer ? Tragedy; attack Gemini Elf")
P(12, "Man's Best Friend", 2000, 4800,
  "hand: Order to Charge, Premature Burial, Megamorph, Axe of Despair; field: Mad Dog of Darkness",
  "field: Blue-Eyes Ultimate Dragon",
  "spell Order to Charge ? foe:Blue-Eyes Ultimate Dragon; spell Premature Burial ? Mad Dog of Darkness; spell Megamorph ? Mad Dog of Darkness; spell Axe of Despair ? Mad Dog of Darkness; attack Mad Dog of Darkness")
P(13, "Do Not Press", 1000, 1000,
  "hand: Breaker the Magical Warrior, Kozaky's Self-Destruct Button",
  "field: Jinzo/special, Trap Master/s; spells: Premature Burial/up@0",
  "summon Breaker the Magical Warrior; effect Breaker the Magical Warrior ? foe:Premature Burial; set Kozaky's Self-Destruct Button; attack Breaker the Magical Warrior -> Trap Master")
P(14, "Two Dragons, One Penguin", 1000, 3500,
  "hand: Cave Dragon, Premature Burial; field: Penguin Soldier/s; graveyard: Divine Dragon Ragnarok",
  "field: Jack's Knight",
  "flip Penguin Soldier ? Penguin Soldier + foe:Jack's Knight; summon Cave Dragon; spell Premature Burial ? Divine Dragon Ragnarok; attack Cave Dragon; attack Divine Dragon Ragnarok")
P(15, "The Sword Unbound", 1000, 1350,
  "hand: Gearfried the Iron Knight, Release Restraint, Lightning Blade; deck: Gearfried the Swordmaster",
  "field: Maiden of the Aqua/d, Crab Turtle",
  "summon Gearfried the Iron Knight; spell Release Restraint; spell Lightning Blade ? Gearfried the Swordmaster ? foe:Maiden of the Aqua; attack Gearfried the Swordmaster -> Crab Turtle")
P(16, "The Price of an Attack", 4000, 3200,
  "hand: Amphibious Bugroth MK-3, Premature Burial, Megamorph; spells: A Legendary Ocean/up; graveyard: Dark Elf",
  "field: Empress Mantis",
  "summon Amphibious Bugroth MK-3; spell Premature Burial ? Dark Elf; spell Megamorph ? Amphibious Bugroth MK-3; attack Dark Elf -> Empress Mantis; attack Amphibious Bugroth MK-3")
P(17, "One Name for All", 1000, 1600,
  "hand: Tribe-Infecting Virus, Mage Power; field: Crass Clown/d; spells: DNA Surgery, Call of the Haunted",
  "field: Jinzo, Blue-Eyes White Dragon, Vorse Raider",
  "summon Tribe-Infecting Virus; position Crass Clown attack ? foe:Jinzo; trap DNA Surgery ? =Dragon; effect Tribe-Infecting Virus ? Mage Power ? =Dragon; trap Call of the Haunted ? Tribe-Infecting Virus; attack Tribe-Infecting Virus")
P(18, "Under the Wall", 1000, 2100,
  "hand: Offerings to the Doomed, Mystic Plasma Zone, Drillago",
  "field: Marauding Captain, Blue-Eyes White Dragon, Summoned Skull",
  "spell Offerings to the Doomed ? foe:Marauding Captain; spell Mystic Plasma Zone; summon Drillago; attack Drillago")
P(19, "The Beast's Bargain", 1000, 3600,
  "hand: Cathedral of Nobles, Mystical Beast Serket; field: Vorse Raider; spells: Call of the Haunted; extra: Blue-Eyes Ultimate Dragon",
  "field: St. Joan",
  "spell Cathedral of Nobles; summon Mystical Beast Serket < Vorse Raider; trap Call of the Haunted ? Vorse Raider; effect Cathedral of Nobles ? Blue-Eyes Ultimate Dragon; attack Blue-Eyes Ultimate Dragon -> St. Joan; attack Vorse Raider")
P(20, "King of Bones", 1000, 3000,
  "hand: Card Destruction, King of the Skull Servants, Skull Servant; field: King of the Skull Servants; deck: Tribute to the Doomed, Skull Servant",
  "field: Blue-Eyes Ultimate Dragon",
  "spell Card Destruction; spell Tribute to the Doomed ? foe:Blue-Eyes Ultimate Dragon; attack King of the Skull Servants")

# --- Level 2 ---------------------------------------------------------------
P(21, "Page One", 2000, 2600,
  "hand: Toon World, Graceful Charity, Gilasaurus, Toon Dark Magician Girl; deck: Dark Magician x2, Skull Servant",
  "field: Blue-Eyes White Dragon",
  "spell Toon World; spell Graceful Charity ? Dark Magician + Dark Magician; special Gilasaurus; summon Toon Dark Magician Girl < Gilasaurus; attack Toon Dark Magician Girl")
P(22, "Wings of the Hero", 1000, 5800,
  "hand: Tsukuyomi, Polymerization, Elemental Hero Avian, Elemental Hero Burstinatrix, Fusion Weapon, Big Bang Shot; extra: Elemental Hero Flame Wingman",
  "field: Blue-Eyes Ultimate Dragon",
  "summon Tsukuyomi ? foe:Blue-Eyes Ultimate Dragon; spell Polymerization; spell Fusion Weapon ? Elemental Hero Flame Wingman; spell Big Bang Shot ? Elemental Hero Flame Wingman; attack Elemental Hero Flame Wingman -> Blue-Eyes Ultimate Dragon; attack Tsukuyomi")
P(23, "Riddle of the Empty Hand", 2000, 3100,
  "hand: Delinquent Duo, Don Zaloog; field: Guardian Sphinx/s",
  "field: Blue-Eyes White Dragon; hand: Kuriboh",
  "flip Guardian Sphinx; spell Delinquent Duo; summon Don Zaloog; attack Don Zaloog; attack Guardian Sphinx")
P(24, "Counting Sheep", 1000, 8300,
  "hand: Scapegoat, United We Stand, Limiter Removal; field: Cannon Soldier",
  "field: Master of Dragon Soldier",
  "spell Scapegoat; spell United We Stand ? Cannon Soldier; spell Limiter Removal; attack Cannon Soldier -> Master of Dragon Soldier; main2; effect Cannon Soldier ? =Sheep Token; effect Cannon Soldier ? =Sheep Token; effect Cannon Soldier ? =Sheep Token; effect Cannon Soldier ? =Sheep Token; effect Cannon Soldier")
P(25, "Taking It Down With Her", 1000, 2200,
  "hand: Marie the Fallen One, Black Pendant; field: Newdoria; spells: Call of the Haunted; graveyard: Mystic Tomato",
  "field: Blowback Dragon",
  "trap Call of the Haunted ? Mystic Tomato; summon Marie the Fallen One < Mystic Tomato; spell Black Pendant ? Newdoria; attack Newdoria -> Blowback Dragon ? foe:Blowback Dragon; attack Marie the Fallen One")
P(26, "Full Hands", 1000, 5700,
  "hand: Cyber Dragon, Snatch Steal; spells: Call of the Haunted; graveyard: Byser Shock",
  "field: Mechanical Hound; spells: Mirror Force, Waboku",
  "special Cyber Dragon; trap Call of the Haunted ? Byser Shock; spell Snatch Steal ? foe:Mechanical Hound; attack Cyber Dragon; attack Byser Shock; attack Mechanical Hound")
P(27, "The Angry Panda", 3500, 2700,
  "hand: Maji-Gire Panda; field: Giant Rat; deck: Giant Rat x2, Hyena x3",
  "field: Gearfried the Iron Knight",
  "summon Maji-Gire Panda; attack Giant Rat -> Gearfried the Iron Knight ? Giant Rat; attack Giant Rat -> Gearfried the Iron Knight ? Giant Rat; attack Giant Rat -> Gearfried the Iron Knight ? Hyena; attack Hyena -> Gearfried the Iron Knight ? Hyena; attack Hyena -> Gearfried the Iron Knight ? Hyena; attack Maji-Gire Panda -> Gearfried the Iron Knight; attack Hyena")
P(28, "City of Heroes", 1000, 2300,
  "hand: Poison of the Old Man, The Warrior Returning Alive; graveyard: Elemental Hero Bubbleman; deck: Skyscraper, Elemental Hero Sparkman",
  "field: Mad Dog of Darkness",
  "spell Poison of the Old Man ? =Inflict; spell The Warrior Returning Alive ? Elemental Hero Bubbleman; special Elemental Hero Bubbleman; spell Skyscraper; summon Elemental Hero Sparkman; attack Elemental Hero Sparkman -> Mad Dog of Darkness; attack Elemental Hero Bubbleman")
P(29, "A Handful of Rock", 1000, 800,
  "hand: Giant Trunade; field: Giant Rat; spells: Huge Revolution, Minefield Eruption, Token Feastevil, Backup Soldier; deck: Enraged Muka Muka",
  "field: Dark Magician Girl; spells: Mirror Force",
  "spell Giant Trunade; attack Giant Rat -> Dark Magician Girl ? Enraged Muka Muka; attack Enraged Muka Muka -> Dark Magician Girl")
P(30, "Cutting Edge", 1500, 5900,
  "hand: Upstart Goblin, Mystic Plasma Zone, Archfiend Soldier; field: KA-2 Des Scissors; deck: Limiter Removal",
  "field: Reshef the Dark Being, Mecha-Dog Marron",
  "spell Upstart Goblin; spell Mystic Plasma Zone; summon Archfiend Soldier; spell Limiter Removal; attack KA-2 Des Scissors -> Reshef the Dark Being; attack Archfiend Soldier -> Mecha-Dog Marron")
P(31, "The Kuriboh Feast", 1000, 2000,
  "field: Airknight Parshath, Kuriboh; spells: Token Feastevil; deck: Multiply",
  "field: Steel Ogre Grotto #1",
  "attack Airknight Parshath -> Steel Ogre Grotto #1; attack Kuriboh; spell Multiply ? Token Feastevil")
P(32, "Drafted Cockroach", 1000, 1500,
  "hand: Lesser Dragon; field: Armed Ninja/s; spells: Conscription",
  "field: Cockroach Knight; spells: Insect Barrier/up",
  "summon Lesser Dragon; flip Armed Ninja ? foe:Insect Barrier; attack Lesser Dragon -> Cockroach Knight; trap Conscription; attack Armed Ninja; attack Cockroach Knight")
P(33, "Passing the Torch", 1000, 4550,
  "hand: Tricky, Premature Burial; field: UFO Turtle, Great Angus/d; deck: Masked Dragon, Element Dragon",
  "field: Hibikime",
  "special Tricky ? Premature Burial; attack UFO Turtle -> Hibikime ? Masked Dragon; attack Masked Dragon -> Hibikime ? Element Dragon; attack Element Dragon -> Hibikime; attack Element Dragon; attack Tricky")
P(34, "The Envoy's Way", 1000, 3000,
  "hand: Tribute to the Doomed, Rare Metal Dragon, Ninja Grandmaster Sasuke, Black Luster Soldier - Envoy of the Beginning; spells: Phoenix Wing Wind Blast",
  "field: Kycoo the Ghost Destroyer; spells: Gravity Bind/up",
  "spell Tribute to the Doomed ? Rare Metal Dragon ? foe:Kycoo the Ghost Destroyer; trap Phoenix Wing Wind Blast ? Ninja Grandmaster Sasuke ? foe:Gravity Bind; special Black Luster Soldier - Envoy of the Beginning; attack Black Luster Soldier - Envoy of the Beginning")
P(35, "Borrowed Fire", 1000, 4000,
  "hand: Lava Golem x2, Change of Heart, Axe of Despair; field: Summoned Skull",
  "field: Mokey Mokey/s, Mokey Mokey/s, Mokey Mokey/s, Skull Servant/s",
  "special Lava Golem ? foe:Mokey Mokey + foe:Mokey Mokey; special Lava Golem ? foe:Lava Golem + foe:Mokey Mokey; spell Change of Heart ? foe:Lava Golem; spell Axe of Despair ? Lava Golem; attack Summoned Skull -> Skull Servant; attack Lava Golem",
  "Four Set monsters stand in for the opponent's Sheep Tokens.")
P(36, "Homecoming", 1000, 4300,
  "hand: Tribute to the Doomed, Black Pendant, Mystical Space Typhoon, Red-Eyes B. Dragon; field: Kozaky/owned, Burning Algae/owned; spells: Fatal Abacus/up",
  "field: Vorse Raider/owned, Marshmallon/d; spells: Snatch Steal/up@0",
  "spell Tribute to the Doomed ? Black Pendant ? foe:Marshmallon; spell Mystical Space Typhoon ? foe:Snatch Steal; attack Vorse Raider; attack Kozaky; attack Burning Algae; main2; summon Red-Eyes B. Dragon < Kozaky, Burning Algae",
  "Fatal Abacus gives the closing Tribute Summon its sting; the Typhoon frees a monster of your own.")
P(37, "Spring Tide", 1300, 5200,
  "hand: Granadora; field: Mysterious Puppeteer/s, Cyber-Stein/s, Hade-Hane/s; spells: Spring of Rebirth/up, Emergency Provisions; extra: Blue-Eyes Ultimate Dragon",
  "hand: Skull Servant",
  "flip Mysterious Puppeteer; summon Granadora; flip Cyber-Stein; flip Hade-Hane ? Hade-Hane + Mysterious Puppeteer + Granadora; spell Emergency Provisions ? Spring of Rebirth; effect Cyber-Stein; attack Cyber-Stein; attack Blue-Eyes Ultimate Dragon",
  "Hade-Hane does the work of the documented Hane-Hane as well.")
P(38, "Her Strength, Your Pain", 1000, 2600,
  "hand: Axe of Despair, Amazoness Swords Woman; spells: DNA Transplant",
  "field: Penumbral Soldier Lady",
  "trap DNA Transplant ? =LIGHT; spell Axe of Despair ? foe:Penumbral Soldier Lady; summon Amazoness Swords Woman; attack Amazoness Swords Woman -> Penumbral Soldier Lady")
P(39, "Frog Chorus", 1000, 5700,
  "hand: Graceful Charity, Des Frog x3, Des Croaking; field: Mother Grizzly; deck: T.A.D.P.O.L.E. x2, Skull Servant",
  "field: Blue-Eyes White Dragon, Millennium Shield/d; spells: Mirror Force",
  "spell Graceful Charity ? T.A.D.P.O.L.E. + T.A.D.P.O.L.E.; summon Des Frog < Mother Grizzly ? Des Frog + Des Frog; spell Des Croaking; attack Des Frog; attack Des Frog; attack Des Frog")
P(40, "Everybody Out", 1000, 3500,
  "hand: Mystic Tomato; field: Indomitable Fighter Lei Lei; spells: Protective Soul Ailin/up@0; deck: Cannon Soldier",
  "field: Mad Sword Beast, Mad Lobster",
  "summon Mystic Tomato; attack Mystic Tomato -> Mad Sword Beast ? Cannon Soldier; attack Indomitable Fighter Lei Lei -> Mad Lobster; attack Cannon Soldier; main2; effect Protective Soul Ailin; effect Cannon Soldier ? Protective Soul Ailin; effect Cannon Soldier ? Indomitable Fighter Lei Lei; effect Cannon Soldier")

# --- Level 3 ---------------------------------------------------------------
P(41, "Minefield", 3000, 2000,
  "hand: Premature Burial, Giant Rat; spells: Minefield Eruption; graveyard: Mine Golem; deck: Mine Golem",
  "field: Valkyrion the Magna Warrior",
  "spell Premature Burial ? Mine Golem; summon Giant Rat; attack Giant Rat -> Valkyrion the Magna Warrior ? Mine Golem; trap Minefield Eruption")
P(42, "The King Rises Twice", 1000, 2000,
  "hand: King of the Skull Servants, Dark Factory of Mass Production, Back to Square One, Tribute to the Doomed; graveyard: Skull Servant x3",
  "field: Blue-Eyes White Dragon x3",
  "summon King of the Skull Servants; spell Dark Factory of Mass Production ? Skull Servant + Skull Servant; spell Back to Square One ? Skull Servant ? foe:Blue-Eyes White Dragon; spell Tribute to the Doomed ? Skull Servant ? foe:Blue-Eyes White Dragon; attack King of the Skull Servants -> Blue-Eyes White Dragon; attack King of the Skull Servants")
P(43, "A Higher Plane", 1000, 5400,
  "hand: Book of Moon, Mad Dog of Darkness, Snatch Steal, Shinato's Ark, Shinato, King of a Higher Plane",
  "field: Meteor B. Dragon, B. Skull Dragon",
  "spell Book of Moon ? foe:Meteor B. Dragon; summon Mad Dog of Darkness; spell Snatch Steal ? foe:B. Skull Dragon; spell Shinato's Ark ? B. Skull Dragon; attack Shinato, King of a Higher Plane -> Meteor B. Dragon; attack Mad Dog of Darkness")
P(44, "Light, Then Dust", 1000, 2200,
  "hand: Swords of Revealing Light, Gilasaurus, Dark Dust Spirit",
  "field: Millennium Shield/s, Mystical Elf/s, Guardian Sphinx/s",
  "spell Swords of Revealing Light; special Gilasaurus; summon Dark Dust Spirit < Gilasaurus; attack Dark Dust Spirit")
P(45, "The Rider's Blade", 1000, 2400,
  "hand: Pitch-Dark Dragon; field: Dark Blade x2, Man-Thro' Tro'",
  "field: Gyaku-Gire Panda/d, Maji-Gire Panda",
  "summon Pitch-Dark Dragon; effect Pitch-Dark Dragon; effect Man-Thro' Tro' ? Dark Blade; attack Dark Blade -> Maji-Gire Panda; main2; effect Man-Thro' Tro' ? Dark Blade")
P(46, "Bring Your Own Sea", 3000, 2500,
  "hand: Salvage, Axe of Despair; field: Mother Grizzly; graveyard: Mother Grizzly, Amphibious Bugroth MK-3; deck: Maiden of the Aqua",
  "field: Blue-Eyes White Dragon",
  "spell Salvage; summon Amphibious Bugroth MK-3; spell Axe of Despair ? Amphibious Bugroth MK-3; attack Mother Grizzly -> Blue-Eyes White Dragon ? Maiden of the Aqua; attack Amphibious Bugroth MK-3")
P(47, "Second Service", 1000, 4100,
  "hand: Black Illusion Ritual, Relinquished, Ritual Weapon; field: Zombyra the Dark; spells: Call of the Haunted",
  "field: Jinzo, Spear Dragon",
  "spell Black Illusion Ritual ? Zombyra the Dark; effect Relinquished ? foe:Jinzo; spell Ritual Weapon ? Relinquished; trap Call of the Haunted ? Zombyra the Dark; attack Zombyra the Dark -> Spear Dragon; attack Relinquished")
P(48, "Twenty Thousand Hands", 1000, 7500,
  "hand: Manju of the Ten Thousand Hands, Reshef the Dark Being, Soul of Purity and Light, Ultra Evolution Pill; field: Manju of the Ten Thousand Hands; deck: Final Ritual of the Ancients",
  "field: Blue-Eyes White Dragon",
  "summon Manju of the Ten Thousand Hands ? Final Ritual of the Ancients; spell Final Ritual of the Ancients ? Manju of the Ten Thousand Hands ? Manju of the Ten Thousand Hands; special Soul of Purity and Light; effect Reshef the Dark Being; attack Reshef the Dark Being; attack Soul of Purity and Light; attack Blue-Eyes White Dragon")
P(49, "Metal Heart", 1000, 1500,
  "hand: Pot of Generosity, Metalzoa, Alpha The Magnet Warrior, Limiter Removal; field: Zoa; spells: Metalmorph",
  "field: Blue-Eyes Ultimate Dragon",
  "trap Metalmorph ? Zoa; spell Pot of Generosity ? Metalzoa + Alpha The Magnet Warrior; effect Metalmorph ? Metalzoa; spell Limiter Removal; attack Metalzoa -> Blue-Eyes Ultimate Dragon")
P(50, "Fire and Wind", 1000, 5500,
  "hand: Book of Moon, Great Angus; field: Sasuke Samurai, Element Dragon",
  "field: Blue-Eyes White Dragon, Kuriboh",
  "spell Book of Moon ? foe:Blue-Eyes White Dragon; summon Great Angus; attack Sasuke Samurai -> Blue-Eyes White Dragon; attack Element Dragon -> Kuriboh; attack Element Dragon; attack Great Angus")
P(51, "Cavalry", 1000, 900,
  "hand: Decayed Commander, Zombie Tiger; field: Giant Rat; deck: Milus Radiant",
  "field: Vorse Raider",
  "summon Decayed Commander ? Zombie Tiger; effect Zombie Tiger; attack Giant Rat -> Vorse Raider ? Milus Radiant; attack Decayed Commander -> Vorse Raider; attack Milus Radiant")
P(52, "Break the Chain", 1700, 1600,
  "hand: Breaker the Magical Warrior, Swords of Revealing Light; spells: Ring of Destruction",
  "field: Millennium Shield/d, Skull Servant/s; spells: Chain Burst/up",
  "summon Breaker the Magical Warrior; effect Breaker the Magical Warrior ? foe:Chain Burst; trap Ring of Destruction ? Breaker the Magical Warrior",
  "The Swords of Revealing Light are a decoy here.")
P(53, "Two Quick Cuts", 1000, 3200,
  "hand: Marauding Captain, Mataza the Zapper, Vorse Raider, Lightning Blade; spells: Curse of Aging, Ring of Destruction",
  "field: Dragon Zombie x2",
  "summon Marauding Captain ? Mataza the Zapper; trap Curse of Aging ? Vorse Raider; spell Lightning Blade ? Mataza the Zapper; attack Mataza the Zapper -> Dragon Zombie; attack Mataza the Zapper -> Dragon Zombie; attack Marauding Captain")
P(54, "The Soft Wall", 5500, 6000,
  "hand: Ancient Gear Golem; field: Cyber-Stein, Mystical Beast Serket; spells: Cathedral of Nobles/up; extra: Cyber End Dragon",
  "field: Marshmallon/d",
  "effect Cyber-Stein; summon Ancient Gear Golem < Mystical Beast Serket, Cyber-Stein; attack Ancient Gear Golem -> Marshmallon; attack Cyber End Dragon -> Marshmallon")
P(55, "Creation and Soul", 1000, 4000,
  "hand: The Creator, Bazoo the Soul-Eater, Premature Burial; field: The Creator Incarnate, Marshmallon; graveyard: Divine Dragon Ragnarok, Skull Servant",
  "field: Luster Dragon",
  "summon The Creator < The Creator Incarnate, Marshmallon; effect The Creator ? The Creator Incarnate ? Bazoo the Soul-Eater; spell Premature Burial ? Bazoo the Soul-Eater; effect Bazoo the Soul-Eater ? Marshmallon + Divine Dragon Ragnarok + Skull Servant; attack Bazoo the Soul-Eater -> Luster Dragon; attack The Creator Incarnate; attack The Creator")
P(56, "Allergic to Jewelry", 500, 1500,
  "hand: Gearfried the Iron Knight, Black Pendant x2; field: Iron Blacksmith Kotetsu/s; deck: Black Pendant, Axe of Despair",
  "field: Blue-Eyes White Dragon",
  "flip Iron Blacksmith Kotetsu ? Black Pendant; summon Gearfried the Iron Knight; spell Black Pendant ? Gearfried the Iron Knight; spell Black Pendant ? Gearfried the Iron Knight; spell Black Pendant ? Gearfried the Iron Knight")
P(57, "Living Arrows", 1000, 2400,
  "hand: Tribute to the Doomed, Summoned Skull, Scapegoat; field: Amazon Archer",
  "field: Marauding Captain, Blue-Eyes White Dragon",
  "spell Tribute to the Doomed ? Summoned Skull ? foe:Marauding Captain; spell Scapegoat; effect Amazon Archer ? =Sheep Token; effect Amazon Archer ? =Sheep Token")
P(58, "Mirror Match", 1000, 3300,
  "hand: Copycat; field: Archfiend Soldier, Giant Orc",
  "field: Mystical Elf, Luminous Soldier",
  "summon Copycat ? foe:Luminous Soldier; attack Archfiend Soldier -> Mystical Elf; attack Copycat -> Luminous Soldier; attack Giant Orc")
P(59, "From the Deep", 1000, 1450,
  "hand: Premature Burial, Catapult Turtle, Umi; field: Gear Golem the Moving Fortress; graveyard: Mermaid Knight",
  "field: Blue-Eyes White Dragon; spells: Gravity Bind/up",
  "spell Premature Burial ? Mermaid Knight; summon Catapult Turtle < Gear Golem the Moving Fortress; spell Umi; effect Catapult Turtle ? Mermaid Knight; effect Catapult Turtle ? Catapult Turtle")
P(60, "The Forbidden One Returns", 1000, 8000,
  "hand: Book of Taiyou, Penguin Soldier, Card Destruction, Skull Servant, Kuriboh; field: Hane-Hane/s, Exodia the Forbidden One/d, Left Arm of the Forbidden One/d, Right Arm of the Forbidden One/d; deck: Left Leg of the Forbidden One, Right Leg of the Forbidden One",
  "field: Blue-Eyes Ultimate Dragon",
  "set Book of Taiyou; setmonster Penguin Soldier; spell Card Destruction; flip Hane-Hane ? Left Arm of the Forbidden One; spell Book of Taiyou ? Exodia the Forbidden One + Right Arm of the Forbidden One")

# --- Level 4 ---------------------------------------------------------------
P(61, "Creation Myth", 1000, 4500,
  "hand: The Creator Incarnate, The Creator, Dark Driceratops, Tricky, Monster Reincarnation",
  "field: Gear Golem the Moving Fortress/d",
  "summon The Creator Incarnate; effect The Creator Incarnate; special Tricky ? Dark Driceratops; effect The Creator ? Dark Driceratops ? Monster Reincarnation; attack Dark Driceratops -> Gear Golem the Moving Fortress; attack The Creator; attack Tricky")
P(62, "Two Meals", 1500, 3300,
  "hand: Magical Scientist, Black Illusion Ritual, Relinquished; extra: Thousand-Eyes Restrict",
  "field: Blue-Eyes White Dragon x2",
  "summon Magical Scientist; effect Magical Scientist; effect Thousand-Eyes Restrict ? foe:Blue-Eyes White Dragon; spell Black Illusion Ritual ? Thousand-Eyes Restrict; effect Relinquished ? foe:Blue-Eyes White Dragon; attack Relinquished; attack Magical Scientist")
P(63, "The Master's Belt", 1000, 3800,
  "hand: Monk Fighter, Master Monk, Legendary Black Belt; spells: Meteorain, Ojama Trio",
  "field: Giant Rat/s",
  "summon Monk Fighter; special Master Monk; spell Legendary Black Belt ? Master Monk; trap Meteorain; attack Master Monk -> Giant Rat; attack Master Monk")
P(64, "Deadly Orchid", 1000, 3700,
  "hand: Vampire Orchis, Des Dendle, Premature Burial; graveyard: Cannon Soldier",
  "field: Silpheed",
  "summon Vampire Orchis ? Des Dendle; effect Des Dendle; spell Premature Burial ? Cannon Soldier; attack Vampire Orchis -> Silpheed; attack Wicked Plant Token; attack Cannon Soldier; main2; effect Cannon Soldier ? Vampire Orchis; effect Cannon Soldier ? =Token; effect Cannon Soldier")
P(65, "The Colony", 1500, 4500,
  "hand: Pinch Hopper, Multiplication of Ants, Arsenal Bug; field: Mystic Tomato; deck: Cannon Soldier",
  "field: Gemini Elf",
  "summon Pinch Hopper; spell Multiplication of Ants ? Pinch Hopper ? Arsenal Bug; attack Mystic Tomato -> Gemini Elf ? Cannon Soldier; attack Arsenal Bug -> Gemini Elf; attack Army Ant Token; attack Army Ant Token; attack Cannon Soldier; main2; effect Cannon Soldier ? =Army Ant; effect Cannon Soldier ? =Army Ant; effect Cannon Soldier ? Arsenal Bug; effect Cannon Soldier")
P(66, "Cease and Desist", 1000, 4600,
  "hand: Back to Square One, Total Defense Shogun, The Shallow Grave, Mataza the Zapper; spells: Ceasefire, Fatal Abacus/up",
  "field: Jinzo; graveyard: Penumbral Soldier Lady",
  "spell Back to Square One ? Total Defense Shogun ? foe:Jinzo; spell The Shallow Grave; summon Mataza the Zapper; trap Ceasefire; attack Total Defense Shogun -> Penumbral Soldier Lady; attack Mataza the Zapper; attack Mataza the Zapper")
P(67, "Life for Life", 3900, 8200,
  "hand: Back to Square One, Monster Reincarnation, Premature Burial; field: Granadora/s, Cyber-Stein/s; graveyard: Sacred Crane; extra: Blue-Eyes Ultimate Dragon",
  "field: Des Lacooda",
  "flip Granadora; spell Back to Square One ? Monster Reincarnation ? Granadora; spell Premature Burial ? Sacred Crane; summon Granadora; flip Cyber-Stein; effect Cyber-Stein; attack Cyber-Stein -> Des Lacooda; attack Blue-Eyes Ultimate Dragon; attack Sacred Crane; attack Granadora")
P(68, "Some Assembly Required", 1000, 2800,
  "hand: Thunder Dragon, The Shallow Grave, Z-Metal Tank, Skull Servant; field: Y-Dragon Head; graveyard: X-Head Cannon; deck: Thunder Dragon x2; extra: XYZ-Dragon Cannon",
  "field: Blue-Eyes White Dragon, Millennium Shield/d; spells: Mirror Force",
  "effect Thunder Dragon ? Thunder Dragon + Thunder Dragon; spell The Shallow Grave ? X-Head Cannon; summon Z-Metal Tank; contact Y-Dragon Head ? XYZ-Dragon Cannon; effect XYZ-Dragon Cannon ? Skull Servant ? foe:Blue-Eyes White Dragon; effect XYZ-Dragon Cannon ? Thunder Dragon ? foe:Millennium Shield; effect XYZ-Dragon Cannon ? Thunder Dragon; attack XYZ-Dragon Cannon")
P(69, "Boulder Toss", 1000, 4000,
  "hand: Marauding Captain, Throwstone Unit, Rush Recklessly; spells: Call of the Haunted; graveyard: Dark Driceratops",
  "field: Jinzo",
  "summon Marauding Captain ? Throwstone Unit; spell Rush Recklessly ? Throwstone Unit; effect Throwstone Unit ? foe:Jinzo ? Marauding Captain; trap Call of the Haunted ? Dark Driceratops; attack Throwstone Unit; attack Dark Driceratops")
P(70, "Assembly Line", 1000, 2450,
  "hand: Cathedral of Nobles, Red Gadget - Stronghold, Catapult Turtle; field: Red Gadget, Yellow Gadget, Green Gadget",
  "field: Blue-Eyes White Dragon; spells: Gravity Bind/up",
  "spell Cathedral of Nobles; set Red Gadget - Stronghold; trap Red Gadget - Stronghold; summon Catapult Turtle < Red Gadget - Stronghold; effect Catapult Turtle ? Red Gadget; effect Catapult Turtle ? Yellow Gadget; effect Catapult Turtle ? Green Gadget; effect Catapult Turtle ? Catapult Turtle",
  "Red Gadget - Stronghold is this game's Stronghold the Moving Fortress.")
P(71, "The Eye of the Storm", 1000, 3300,
  "hand: Mokey Mokey, Special Hurricane, Sangan, Black Luster Soldier - Envoy of the Beginning; spells: Ring of Destruction",
  "field: B. Skull Dragon/special, Cyber End Dragon/special",
  "summon Mokey Mokey; trap Ring of Destruction ? Mokey Mokey; spell Special Hurricane ? Sangan; special Black Luster Soldier - Envoy of the Beginning; attack Black Luster Soldier - Envoy of the Beginning")
P(72, "A Little Faith", 1000, 2700,
  "hand: Monster Reincarnation, Summoned Skull; field: Magician of Faith/s; graveyard: Mataza the Zapper, Axe of Despair, Dark Hole",
  "field: Giant Orc",
  "spell Monster Reincarnation ? Mataza the Zapper; flip Magician of Faith ? Axe of Despair; summon Mataza the Zapper; spell Axe of Despair ? Mataza the Zapper; attack Mataza the Zapper -> Giant Orc; attack Mataza the Zapper; attack Magician of Faith")
P(73, "Seven Cards Too Many", 1000, 3800,
  "hand: Tsukuyomi, Premature Burial; field: Des Koala; graveyard: Sasuke Samurai #3",
  "field: Gora Turtle; deck: Skull Servant x3, Kuriboh x3, Mokey Mokey x3",
  "summon Tsukuyomi ? Des Koala; spell Premature Burial ? Sasuke Samurai #3; attack Tsukuyomi -> Gora Turtle; attack Sasuke Samurai #3; main2; flip Des Koala")
P(74, "A Feast of Tokens", 1000, 6000,
  "hand: Statue of the Wicked, Mystical Space Typhoon; field: Catapult Turtle/s, Gyaku-Gire Panda; spells: Ojama Trio, Token Feastevil",
  "field: Kangaroo Champ",
  "flip Catapult Turtle; set Statue of the Wicked; trap Ojama Trio; attack Gyaku-Gire Panda -> Kangaroo Champ; spell Mystical Space Typhoon ? Statue of the Wicked ? Token Feastevil; attack Catapult Turtle; main2; effect Catapult Turtle ? Gyaku-Gire Panda; effect Catapult Turtle ? Catapult Turtle")
P(75, "A Costly Guard", 2000, 2000,
  "hand: X-Head Cannon, Pot of Generosity, Y-Dragon Head, Z-Metal Tank, Skull Servant; field: Shining Angel x2; extra: XYZ-Dragon Cannon",
  "field: Granadora; spells: Waboku",
  "summon X-Head Cannon; spell Pot of Generosity ? Y-Dragon Head + Z-Metal Tank; attack Shining Angel -> Granadora ? Z-Metal Tank; attack Shining Angel -> Granadora ? Y-Dragon Head; main2; contact X-Head Cannon ? XYZ-Dragon Cannon; effect XYZ-Dragon Cannon ? Skull Servant ? foe:Granadora")
P(76, "March of the Beasts", 1000, 5400,
  "hand: Big Koala, Bazoo the Soul-Eater, The Big March of Animals; field: White Ninja/s; spells: Ninjitsu Art of Transformation",
  "field: Castle Gate/d",
  "flip White Ninja ? foe:Castle Gate; trap Ninjitsu Art of Transformation ? White Ninja ? Big Koala; summon Bazoo the Soul-Eater; effect Bazoo the Soul-Eater ? White Ninja; spell The Big March of Animals; attack Big Koala; attack Bazoo the Soul-Eater")
P(77, "Two Walls and a Drill", 1000, 2400,
  "hand: Mystical Space Typhoon, Smashing Ground, Drillroid, Premature Burial; graveyard: Rare Metal Dragon",
  "field: Millennium Shield/d, Mystical Elf/d; spells: Gravity Bind/up",
  "spell Mystical Space Typhoon ? foe:Gravity Bind; spell Smashing Ground; summon Drillroid; spell Premature Burial ? Rare Metal Dragon; attack Drillroid -> Mystical Elf; attack Rare Metal Dragon",
  "Smashing Ground stands in for Shield Crush, which this game does not have; Gravity Bind takes the Stronghold's place.")
P(78, "Launch Sequence", 2000, 2200,
  "field: Mystic Tomato, Catapult Turtle, X-Head Cannon; deck: Sangan, Z-Metal Tank; extra: XZ-Tank Cannon",
  "field: Luster Dragon",
  "attack Mystic Tomato -> Luster Dragon ? Sangan; main2; effect Catapult Turtle ? Sangan ? Z-Metal Tank; summon Z-Metal Tank; contact X-Head Cannon ? XZ-Tank Cannon; effect Catapult Turtle ? XZ-Tank Cannon; effect Catapult Turtle ? Catapult Turtle")
P(79, "The Firestorm Verdict", 1000, 6100,
  "hand: Mystical Space Typhoon, Thestalos the Firestorm Monarch, Premature Burial; field: Hane-Hane/s; graveyard: Blue-Eyes White Dragon",
  "field: Shinato, King of a Higher Plane/special, Guardian Angel Joan; spells: Call of the Haunted/up@0",
  "spell Mystical Space Typhoon ? foe:Call of the Haunted; flip Hane-Hane ? foe:Guardian Angel Joan; summon Thestalos the Firestorm Monarch < Hane-Hane; spell Premature Burial ? Blue-Eyes White Dragon; attack Thestalos the Firestorm Monarch; attack Blue-Eyes White Dragon")
P(80, "Faith Restored", 1000, 1400,
  "hand: Tsukuyomi, Lightning Vortex, Skull Servant; field: Magician of Faith; graveyard: Swords of Revealing Light, Dark Hole",
  "field: Millennium Shield/s, Mystical Elf/s",
  "summon Tsukuyomi ? Magician of Faith; flip Magician of Faith ? Swords of Revealing Light; spell Swords of Revealing Light; spell Lightning Vortex ? Skull Servant; attack Tsukuyomi; attack Magician of Faith")

# --- Level 5 ---------------------------------------------------------------
P(81, "Nothing Left to Bury", 1000, 5200,
  "hand: Banisher of the Light, Soul Release, Card Destruction; field: Penguin Soldier/s, Needle Worm/s; spells: D.D. Dynamite",
  "field: Blue-Eyes White Dragon, Jinzo; graveyard: Skull Servant x3, Kuriboh, Mokey Mokey; deck: Gemini Elf x3, Vorse Raider x3, Luster Dragon x3, Dark Blade",
  "flip Penguin Soldier ? foe:Blue-Eyes White Dragon + foe:Jinzo; summon Banisher of the Light; spell Soul Release ? foe:Skull Servant + foe:Skull Servant + foe:Skull Servant + foe:Kuriboh + foe:Mokey Mokey; flip Needle Worm; spell Card Destruction; trap D.D. Dynamite; attack Penguin Soldier; attack Needle Worm; attack Banisher of the Light")
P(82, "Trial by Fire", 12000, 6500,
  "hand: UFO Turtle; field: Molten Behemoth/s; spells: Ring of Destruction; deck: UFO Turtle x2, Masked Dragon x3",
  "field: Buster Blader",
  "flip Molten Behemoth; summon UFO Turtle; attack UFO Turtle -> Buster Blader ? UFO Turtle; attack UFO Turtle -> Buster Blader ? UFO Turtle; attack UFO Turtle -> Buster Blader ? Masked Dragon; attack Masked Dragon -> Buster Blader ? Masked Dragon; attack Masked Dragon -> Buster Blader ? Masked Dragon; trap Ring of Destruction ? foe:Buster Blader; attack Molten Behemoth; attack Masked Dragon")
P(83, "The Mokey Uprising", 5500, 5550,
  "hand: Mokey Mokey x3, Polymerization; field: Catapult Turtle/s; spells: Mokey Mokey Smackdown/up, Call of the Haunted; extra: Mokey Mokey King",
  "field: Big Koala",
  "flip Catapult Turtle; spell Polymerization; attack Mokey Mokey King -> Big Koala; attack Mokey Mokey -> Big Koala; attack Mokey Mokey -> Big Koala; attack Mokey Mokey; trap Call of the Haunted ? Mokey Mokey; attack Mokey Mokey; attack Catapult Turtle; main2; effect Catapult Turtle ? Mokey Mokey; effect Catapult Turtle ? Mokey Mokey; effect Catapult Turtle ? Mokey Mokey; effect Catapult Turtle ? Catapult Turtle",
  "Mokey Mokey Smackdown is already on the field; without it the documented attacks could not win.")
P(84, "Exile's Return", 1000, 3500,
  "hand: Premature Burial, The Warrior Returning Alive, Axe of Despair, Mataza the Zapper; graveyard: Exiled Force, Marauding Captain",
  "field: Giant Germ, Giant Axe Mummy/s",
  "spell Premature Burial ? Exiled Force; effect Exiled Force ? foe:Giant Germ; spell The Warrior Returning Alive ? Marauding Captain; summon Marauding Captain ? Mataza the Zapper; spell Axe of Despair ? Mataza the Zapper; attack Mataza the Zapper -> Giant Axe Mummy; attack Mataza the Zapper; attack Marauding Captain")
P(85, "Power to the People", 1000, 3100,
  "hand: Tsukuyomi, Monster Reincarnation, United Resistance, Premature Burial; field: Oppressed People/d; spells: Call of the Haunted, Huge Revolution; graveyard: Bokoichi the Freightening Car, People Running About",
  "field: Spell Canceller, Blue-Eyes White Dragon; spells: Mirror Force; hand: Kuriboh",
  "summon Tsukuyomi ? foe:Spell Canceller; spell Monster Reincarnation ? United Resistance ? Bokoichi the Freightening Car; trap Call of the Haunted ? People Running About; spell Premature Burial ? United Resistance; trap Huge Revolution; position Oppressed People attack; attack Tsukuyomi; attack People Running About; attack United Resistance; attack Oppressed People")
P(86, "The Tomb Gives Up Its Own", 3000, 4500,
  "hand: Pyramid Turtle, Offerings to the Doomed; field: Giant Germ; deck: Giant Germ x2, Pyramid Turtle x2, Shadow Ghoul",
  "field: White Magical Hat, Shining Angel",
  "summon Pyramid Turtle; attack Giant Germ -> White Magical Hat ? Giant Germ + Giant Germ; attack Pyramid Turtle -> Shining Angel ? Pyramid Turtle; attack Pyramid Turtle -> Shining Angel ? Pyramid Turtle; attack Pyramid Turtle -> Shining Angel ? Shadow Ghoul; spell Offerings to the Doomed ? foe:Shining Angel; attack Shadow Ghoul; attack Giant Germ; attack Giant Germ")
P(87, "Nothing Up My Sleeve", 2000, 5200,
  "hand: Theban Nightmare, Premature Burial, Gilasaurus, Emergency Provisions, Smashing Ground; field: Injection Fairy Lily; graveyard: Theban Nightmare",
  "field: Metal Armored Bug x3",
  "summon Theban Nightmare; spell Premature Burial ? Theban Nightmare; special Gilasaurus; spell Emergency Provisions ? Premature Burial; spell Smashing Ground; attack Injection Fairy Lily -> Metal Armored Bug; attack Theban Nightmare -> Metal Armored Bug; attack Theban Nightmare; attack Gilasaurus")
P(88, "Five Pieces", 3000, 8000,
  "hand: Painful Choice, Monster Reincarnation, Kuriboh; field: Mystic Tomato; spells: Backup Soldier; deck: Exodia the Forbidden One, Left Arm of the Forbidden One, Right Arm of the Forbidden One, Left Leg of the Forbidden One, Right Leg of the Forbidden One, Skull Servant",
  "field: Blue-Eyes White Dragon, Wall of Illusion/d",
  "attack Mystic Tomato -> Blue-Eyes White Dragon ? Exodia the Forbidden One; attack Exodia the Forbidden One -> Wall of Illusion; main2; spell Painful Choice ? Left Arm of the Forbidden One + Right Arm of the Forbidden One + Left Leg of the Forbidden One + Right Leg of the Forbidden One + Skull Servant; trap Backup Soldier ? Left Arm of the Forbidden One + Right Arm of the Forbidden One + Left Leg of the Forbidden One; spell Monster Reincarnation ? Skull Servant ? Right Leg of the Forbidden One")
P(89, "Night Shift at the Tomb", 1000, 5100,
  "hand: The Shallow Grave, Book of Taiyou, Mystic Tomato, Nobleman of Crossout; graveyard: Gravekeeper's Spy; deck: Gravekeeper's Spear Soldier, Gravekeeper's Cannonholder",
  "field: Don Zaloog, Slate Warrior/s; graveyard: Giant Axe Mummy",
  "spell The Shallow Grave; spell Book of Taiyou ? Gravekeeper's Spy ? Gravekeeper's Spear Soldier; summon Mystic Tomato; spell Nobleman of Crossout ? foe:Giant Axe Mummy; attack Mystic Tomato -> Don Zaloog ? Gravekeeper's Cannonholder; attack Gravekeeper's Spear Soldier -> Slate Warrior; attack Gravekeeper's Spy; attack Gravekeeper's Cannonholder; main2; effect Gravekeeper's Cannonholder ? Gravekeeper's Spy; effect Gravekeeper's Cannonholder ? Gravekeeper's Spear Soldier")
P(90, "Three Thousand-Year Walls", 1000, 1600,
  "hand: Graceful Charity, Marauding Captain, Exiled Force, Premature Burial, Mage Power, Big Bang Shot; deck: Mataza the Zapper, Total Defense Shogun, Waboku",
  "field: Millennium Shield/d x3",
  "spell Graceful Charity ? Mataza the Zapper + Total Defense Shogun; summon Marauding Captain ? Exiled Force; effect Exiled Force ? foe:Millennium Shield; spell Premature Burial ? Mataza the Zapper; spell Mage Power ? Mataza the Zapper; spell Big Bang Shot ? Mataza the Zapper; attack Mataza the Zapper -> Millennium Shield; attack Mataza the Zapper -> Millennium Shield; attack Marauding Captain")
P(91, "High Tide", 2000, 8725,
  "hand: Salvage, A Legendary Ocean; field: Mother Grizzly; spells: Call of the Haunted; graveyard: Fenrir, Star Boy, Granadora, Mother Grizzly, Amphibian Beast; deck: Catapult Turtle",
  "field: Blue-Eyes White Dragon",
  "spell Salvage ? Fenrir + Star Boy; special Fenrir; trap Call of the Haunted ? Amphibian Beast; spell A Legendary Ocean; summon Star Boy; attack Mother Grizzly -> Blue-Eyes White Dragon ? Catapult Turtle; attack Amphibian Beast -> Blue-Eyes White Dragon; attack Fenrir; attack Star Boy; attack Catapult Turtle; main2; effect Catapult Turtle ? Amphibian Beast; effect Catapult Turtle ? Fenrir; effect Catapult Turtle ? Star Boy; effect Catapult Turtle ? Catapult Turtle")
P(92, "Twin Black Skulls", 1000, 6400,
  "hand: Back to Square One, Summoned Skull, Polymerization, Red-Eyes B. Dragon, Dragon's Mirror; spells: Conscription; extra: B. Skull Dragon x2",
  "field: Summoned Skull; deck: Skull Servant",
  "spell Back to Square One ? Summoned Skull ? foe:Summoned Skull; trap Conscription; spell Polymerization; spell Dragon's Mirror; attack B. Skull Dragon; attack B. Skull Dragon")
P(93, "Through Light and Darkness", 1500, 4600,
  "hand: Card of Safe Return, A Feather of the Phoenix, Dark Magician, Upstart Goblin, Dedication through Light and Darkness; field: Skilled Dark Magician; graveyard: Thousand Knives; deck: Tremendous Fire, Megamorph, Dark Magician of Chaos",
  "field: Blue-Eyes White Dragon",
  "spell Card of Safe Return; spell A Feather of the Phoenix ? Dark Magician ? Thousand Knives; spell Upstart Goblin; effect Skilled Dark Magician ? Dark Magician; spell Thousand Knives ? foe:Blue-Eyes White Dragon; spell Dedication through Light and Darkness ? Dark Magician of Chaos ? Upstart Goblin; spell Upstart Goblin; spell Tremendous Fire; spell Megamorph ? Dark Magician of Chaos; attack Dark Magician of Chaos")
P(94, "The Third Sphinx", 1100, 6900,
  "hand: Dark Hole, Snatch Steal, Theinen the Great Sphinx, Big Bang Shot; field: Andro Sphinx, Sphinx Teleia; spells: Pyramid of Light/up",
  "field: Blue-Eyes Ultimate Dragon, Master of Oz",
  "spell Dark Hole ? Theinen the Great Sphinx; spell Big Bang Shot ? Theinen the Great Sphinx; attack Theinen the Great Sphinx")
P(95, "Let Go", 1500, 6900,
  "hand: Dark Hole, Injection Fairy Lily; field: Blue-Eyes Ultimate Dragon/owned; spells: Snatch Steal/up@0, Emergency Provisions",
  "field: Wall of Illusion",
  "set Dark Hole; summon Injection Fairy Lily; attack Blue-Eyes Ultimate Dragon -> Wall of Illusion; spell Emergency Provisions; attack Injection Fairy Lily")
P(96, "The End of Everything", 2000, 6300,
  "hand: Giant Trunade, Special Hurricane, Breaker the Magical Warrior, Chaos Emperor Dragon - Envoy of the End, Premature Burial; field: Wingweaver/special; graveyard: Kycoo the Ghost Destroyer",
  "field: Giga Gagagigo/special, Blue-Eyes White Dragon/special, Jinzo/special; spells: Premature Burial/up@1, Autonomous Action Unit/up@2",
  "spell Giant Trunade; spell Special Hurricane ? Breaker the Magical Warrior; special Chaos Emperor Dragon - Envoy of the End; spell Premature Burial ? Kycoo the Ghost Destroyer; attack Kycoo the Ghost Destroyer; attack Chaos Emperor Dragon - Envoy of the End; main2; effect Chaos Emperor Dragon - Envoy of the End")
P(97, "Ten Counters", 1500, 2900,
  "hand: Reinforcement of the Army, The Warrior Returning Alive, Toon Table of Contents, Sword of Deep-Seated, Upstart Goblin; field: Blast Magician; graveyard: Marauding Captain; deck: Gearfried the Iron Knight, Toon Table of Contents x2, Toon World, Upstart Goblin",
  "field: Blue-Eyes White Dragon x2",
  "spell Reinforcement of the Army ? Gearfried the Iron Knight; spell The Warrior Returning Alive ? Marauding Captain; spell Toon Table of Contents ? Toon Table of Contents; spell Toon Table of Contents ? Toon Table of Contents; spell Toon Table of Contents ? Toon World; summon Marauding Captain ? Gearfried the Iron Knight; spell Upstart Goblin; spell Sword of Deep-Seated ? Gearfried the Iron Knight; spell Upstart Goblin; spell Sword of Deep-Seated ? Blast Magician; spell Toon World; effect Blast Magician ? foe:Blue-Eyes White Dragon; effect Blast Magician; attack Blast Magician; attack Marauding Captain; attack Gearfried the Iron Knight")
P(98, "The Legendary Flame", 1000, 2800,
  "hand: Sonic Bird, Legendary Flame Lord, Mystical Space Typhoon, Graceful Charity, Upstart Goblin, Fenrir; field: Mother Grizzly; graveyard: Star Boy; deck: Incandescent Ordeal, Skull Servant x3, Kuriboh",
  "field: Blue-Eyes White Dragon, Jinzo; spells: Swords of Revealing Light/up",
  "summon Sonic Bird ? Incandescent Ordeal; spell Incandescent Ordeal ? Sonic Bird ? Mother Grizzly; spell Mystical Space Typhoon ? foe:Swords of Revealing Light; spell Graceful Charity ? Skull Servant + Skull Servant; spell Upstart Goblin; effect Legendary Flame Lord; special Fenrir; attack Legendary Flame Lord; attack Fenrir",
  "An Upstart Goblin supplies the third Spell Counter.")
P(99, "Dragons in Relay", 3000, 2000,
  "hand: Monster Reincarnation, Rare Metal Dragon, Premature Burial, Monster Reborn; field: Kaiser Glider, Breaker the Magical Warrior, Reflect Bounder; graveyard: Blue-Eyes White Dragon",
  "field: Big Koala, Master of Oz, Jinzo",
  "spell Monster Reincarnation ? Rare Metal Dragon ? Blue-Eyes White Dragon; summon Blue-Eyes White Dragon < Kaiser Glider, Breaker the Magical Warrior; spell Premature Burial ? Rare Metal Dragon; spell Monster Reborn ? Kaiser Glider; attack Kaiser Glider -> Big Koala ? foe:Master of Oz; attack Rare Metal Dragon -> Jinzo; attack Blue-Eyes White Dragon -> Big Koala; attack Reflect Bounder")
P(100, "After the Flood", 1000, 4700,
  "hand: Spell Canceller, Monster Reborn; field: Invader of Darkness; spells: Torrential Tribute, Call of the Haunted",
  "field: Blue-Eyes Ultimate Dragon, Master of Oz, Millennium Shield/d",
  "summon Spell Canceller < Invader of Darkness ? Torrential Tribute; spell Monster Reborn ? Invader of Darkness; trap Call of the Haunted ? Spell Canceller; attack Invader of Darkness; attack Spell Canceller")
