"""What Tools/dress_island.py puts where: the hand-placed scenes, the people in them, flocks, fireflies, sounds.

A scene has an anchor (x east, y north, metres), a facing and a list of things in its own frame: +x to the
right, -y towards the front, +y behind, for a viewer standing in front of it. Yaw 0 fronts south, 90 east, 180
north, -90 west, as the props do. One thing is

    Name@dx,dy[,turn][*scale][^height]

with the catalog name less its SM_. `^height` stands it on the thing before it. `Fire` is the campfire with its
flames, smoke and night light. People are dicts with `at` = (dx, dy, turn); turn 0 looks out of the front.

z picks a floor by its height where several lie over each other (a deck over the water). road=True allows a
scene on the edge of the breakwater, which is a road from end to end.
"""

from types import SimpleNamespace

SCENES = []


def scene(area, name, x, y, yaw, items, people=(), z=None, road=False):
    SCENES.append(SimpleNamespace(area=area, name=name, x=x, y=y, yaw=yaw, items=items, people=list(people), z=z, road=road))


def who(name, at, cast, dorm, hair, *lines, scale=1.0, tint=True):
    return dict(name=name, at=at, cast=cast, dorm=dorm, hair=hair, lines=list(lines), scale=scale, tint=tint)


M, F, G = "student_m1", "student_f1", "student_f2"
BLACK, BROWN, FAIR, RED, GREY, BLUE = ([0.05, 0.05, 0.06], [0.26, 0.14, 0.07], [0.7, 0.52, 0.25], [0.45, 0.12, 0.06],
                                       [0.45, 0.45, 0.47], [0.1, 0.18, 0.4])

# ------------------------------------------------------------------ harbour: freight, fish and waiting for the ferry
scene("harbor", "luggage for the ferry", 70, -1064, 90,
      "Bench@0,0 Int_Suitcase@-1.9,-.2,80 Int_Suitcase@1.7,-.4,12 Int_HandTruck@2.9,.5,20 Int_Suitcase@3.2,-1.1,4 Int_Suitcase@3.3,-2.1,-9")
scene("harbor", "freight by the crane", 22, -1086, 0,
      "Container_Blue@0,0,8 Crate@4.6,.7,10 Crate@4.7,.7,33^.96 Crate@6,.2,-5 PalletSacks@4.9,-1.6,12 Barrel@-4,.6 Barrel@-4.1,-.3 RopeCoil@1.4,-2.4,40")
scene("harbor", "fishing corner", -92, -1121.6, 0,
      "FishingRod@0,0 Int_FoldingStool@1.3,.9,20 Int_Bucket@1.4,-.2 FishingRod@3.4,.1,8 Int_Basket@4.4,1.4,30 Crate@5.4,1.6,12",
      [who("Heihachi Mizuno", (2.2, .9, 0), M, "white", GREY, "Forty years on this quay. The fish still open with a better hand.",
           "Quiet, please. The bream can hear a shuffle from here.", "Ferry days are bad days. Too much propeller.", scale=0.98)])
scene("harbor", "nets drying", -84, -1094, 20,
      "NetRack@0,0 NetRack@.6,3.2,8 RopeCoil@-3.2,-.6,10 Barrel@3.9,.4 Barrel@3.7,1.2 Int_Lifebuoy@3.9,.05,0 Int_Boots@-2.9,1.2,60")
scene("harbor", "quayside fish market", 56, -1086, 180,
      "MarketStall_Fish@0,0 Crate@3.2,.9,14 Crate@3.2,.9,-20^.96 MarketStall_Fruit@-6.2,.5,-8 PalletSacks@-3.1,1.7,10 TrashBin@3.3,-1",
      [who("Umeko Hara", (.2, 1.5, 0), G, "white", GREY, "Fresh this morning! The mackerel, I mean. The joke is older.",
           "Slifer cooks buy the small ones. Obelisk cooks buy the ones with a story.", "Pay in coins, please. I do not take rare cards.")])
scene("harbor", "quay entrance board", 57, -1022, -90, "NoticeBoard@0,0 FlowerTub@-1.9,.1 FlowerTub@1.9,-.1*.9 TrashBin@3.3,.2")
scene("harbor", "warehouse delivery", 34, -1068, 90,
      "HandCart@0,0,6 PalletSacks@2.7,.8,8 PalletSacks@2.8,2.5,-6 Crate@-2.9,1.2,20 Int_Clipboard@-2.9,1.2,30^.96 Int_HandTruck@4.3,-.2,60")
scene("harbor", "heliport wait", -94, -1051, -90, "Bench@0,0 Int_Suitcase@1.7,.1,86 Int_Toolbox@-1.6,-.2,20 Barrel@-2.4,.4 Barrel@-3.1,.3")
scene("harbor", "sea benches", 98, -1101, 0, "Bench@-1.7,0,-6 Bench@1.7,0,6 Int_Binoculars@1.9,0,30^.45 FlowerTub@0,.2 TrashBin@3.6,.2")
scene("harbor", "mooring gear", 58, -1121, 0, "RopeCoil@0,0 RopeCoil@1.8,.3,120 Crate@-1.8,.5,8 Int_Lifebuoy@-1.8,-.3 Int_Bucket@-.8,1.1")
scene("harbor", "yard stack", -32, -1088, 90, "Container_Red@0,0,-3 Container_Yellow@.5,3,5 Crate@4.4,.2 Barrel@4.3,1.6 Barrel@5,1.4 Barrel@4.7,2.2 LogPile@-4.9,1,88")

# ------------------------------------------------------------------ lighthouse and the breakwater
scene("lighthouse", "star watch", 290.5, -1238, -60, "Telescope@0,0 Int_FoldingStool@1.2,.5,-20 Int_Lantern@-.9,.6 Crate@2.3,1,15 Int_Binoculars@2.3,1,40^.96", z=4.4)
scene("lighthouse", "keeper's gear", 309.8, -1240, 60, "RopeCoil@0,0 Barrel@1.3,.7 Barrel@1.9,.2 Int_Toolbox@-1,.5,25 Int_Bucket@-1.4,-.1 Int_Broom@1.4,-.3,20", z=4.4)
scene("lighthouse", "breakwater anglers", 272, -1195, 130, "FishingRod@0,0 Int_Bucket@.4,-.6 Int_FoldingStool@-1.2,.8,15 Int_Basket@-.5,1.6,40", z=5.0, road=True)
scene("lighthouse", "washed-up buoy", 288.8, -1229, -148, "Buoy@0,0 RopeCoil@1.2,.2,70 Driftwood_A@-1.8,.8,20*.6", z=4.4)

# ------------------------------------------------------------------ plaza and the academy front: the campus lives here
scene("plaza", "terrace cafe", 46, 50, 0,
      "BeachUmbrella@0,0 Int_CafeTable@0,-1.1 Int_Croissant@.1,-1.1,20^.5 Int_CafeChair@-1,-1.1,90 Int_CafeChair@1.1,-1.2,-80"
      " BeachUmbrella@5.2,1.1,20 Int_CafeTable@5.2,-.2,12 Int_TeaSet@5.2,-.2,12^.5 Int_CafeChair@4.1,-.1,80 Int_CafeChair@5.7,.9,-10 FlowerTub@2.7,2.4 FlowerTub@8,1.4*.9")
scene("plaza", "bread stall", 62, 58, 0, "MarketStall_Bread@0,0 Crate@-3.1,.6,8 Int_Basket@-3.1,.6,20^.96 PalletSacks@3.3,.8,-8",
      [who("Sumire Kuze", (.1, 1.5, 0), F, "white", RED, "Sandwiches are drawn at random. That is the fun, and also the policy.",
           "Golden egg bread? One a day. You are never early enough.", "Eat before your duel. Hungry people forget their traps.")])
scene("plaza", "card table regulars", -48, 48, 0,
      "Int_RoundTable@0,0 CardSpread@0,0,90^.76 Int_PlasticChair@-1,0,90 Int_PlasticChair@1,.1,-85 Int_RoundTable@4.4,1.2 CardSpread@4.4,1.2,20^.76"
      " Int_PlasticChair@4.1,2.3,5 Int_PlasticChair@4.9,.2,190 TrashBin@2.3,2.6",
      [who("Rin Asakura", (-1.9, -.2, -90), F, "ra", BLACK, "Don't touch the table. It is his turn, and it has been for ten minutes.",
           "He is counting my graveyard again. It is six. It was six before.", "Winner keeps the seat. I have been sitting since breakfast."),
       who("Daigo Sera", (1.9, 1, 60), M, "slifer", FAIR, "I have the perfect answer in hand. I just need a question that fits.",
           "She plays fast so I play slow. That is called tempo.", "If I lose this one, tell them the wind took a card.")])
scene("plaza", "reading corner", -70, 48, 0, "NoticeBoard@0,0 FlowerTub@-2,-.1 FlowerTub@2,.1*.9 Bench@4.2,-.6,-30 Int_Books@4.5,-.7,-10^.5")
scene("plaza", "gardener's round", -84, 8, 90, "HandCart@0,0,-4 FlowerTub@2.6,.4 FlowerTub@3.7,.1*.85 FlowerTub@3,-1*.9 Int_Bucket@1.6,-1.1 Int_Broom@-1.5,1.1,40")
scene("plaza", "club recruitment", 84, -44, -90, "Int_CafeTable@0,0 Int_PlasticChair@.3,1,5 NoticeBoard@2.6,.6,-12 Int_Ball@-1.2,-.3 Crate@-1.9,.6,20 Int_Camera@-1.9,.6,30^.96")
scene("plaza", "tea in the sun", 80, 46, -90, "Int_WoodSofa@0,0 Int_CafeTable@0,-1.3 Int_TeaSet@0,-1.3,8^.5 FlowerTub@2,.1 Int_GreenChair@-1.6,-1.7,140")
scene("plaza", "gate flowers", -32, -60, 180, "FlowerTub@0,0 FlowerTub@1.1,.3*.8 Bench@-2.3,.1 FlowerTub@-4.4,.2*.9")
scene("academy", "steps meeting point", 58, 74, 0, "Bench@-1.6,0,-15 Bench@1.7,.1,15 FlowerTub@0,.5 Int_Suitcase@3.3,-.3,70")
scene("academy", "photo spot", -60, 74, 0, "FlowerTub@-1.5,.3 FlowerTub@1.5,.3 FlowerTub@0,.8*1.1 Crate@.2,-3.4,8 Int_Camera@.2,-3.4,180^.96")

# ------------------------------------------------------------------ Slifer Red: washing, a fire and duels on crates
scene("slifer", "washing day", -1046, -230, 160, "LaundryLine@0,0 LaundryLine@.7,2.6,6 Int_Basket@2,-1.5,30 Int_FoldingStool@-1.4,-1.7,10")
scene("slifer", "evening fire", -1036, -290, 60,
      "Fire@0,0 Stump_A@-1.9,1.2,20*.8 Stump_A@.2,2.3,70*.75 Int_Ukulele@.2,2.3,20^.42 Stump_A@2.2,.8,130*.8 Driftwood_A@-.3,-2.5,4*.7 Int_Basket@1.7,2.4,30 LogPile@5,2.5,95",
      [who("Haru Minase", (1.3, 1.9, 10), M, "slifer", BROWN, "Red dorm rule: whoever finds the wood picks the song.",
           "The roof leaks, the rice is plain and I would not swap it.", "Obelisk has chandeliers. We have sparks. Ours move."),
       who("Botan Ueki", (-1.6, -1.1, 130), G, "slifer", BLACK, "Lose a duel, cook for a day. I cook very well by now.",
           "If you hold the fish too close you get charcoal and an apology.", "Stories after dark only. The one with the headless knight is mine.")])
scene("slifer", "duel on a crate", -1034, -276, 90,
      "Crate@0,0,4 CardSpread@0,0,90^.96 Int_Stool@-1.3,0,90 Int_Stool@1.3,.1,-90 Barrel@.4,1.7 Barrel@-.4,1.8")
scene("slifer", "home-made training yard", -1056, -302, 20, "HayBales@0,1.6 DuelDummy@-1.9,0,-10 DuelDummy@1.4,-.3,12 Int_BaseballBat@.2,.4,10 Int_Bucket@-3,.8")
scene("slifer", "kitchen woodpile", -1050, -284, 90, "LogPile@0,0,90 Stump_A@-2.2,-.3*.8 Int_Bucket@-2.6,1 Int_Basket@2,-.5,20")
scene("slifer", "yard notice", -1024, -254, 180, "NoticeBoard@0,0 Crate@-2,.4,12 Int_Boots@-2,-.6,20 FlowerTub@2,.2*.85")
scene("slifer", "vegetable patch", -1040, -314, 0, "VegBed@0,0 VegBed@.2,2.3,3 Int_Bucket@2.2,.2 HandCart@4.3,1.4,80")

# ------------------------------------------------------------------ Ra Yellow: tidy, curious, always testing something
scene("ra", "notice corner", -632.5, -588, -90, "NoticeBoard@0,0 Bench@2.6,.3 FlowerBush_Yellow@4.6,.7*.8 FlowerBush_Yellow@-2,.6*.9")
scene("ra", "kitchen garden", -734, -624, 40, "VegBed@0,0 VegBed@3.8,.3,4 VegBed@.3,2.6,-3 HandCart@3.6,3.2,10 Int_Bucket@1.9,-1.1")
scene("ra", "study blanket", -648, -668, 200, "PicnicBlanket@0,0 Int_Books@-1.6,.3,20 Int_Basket@1.5,.4,-20 Int_Radio@1.6,-.5,30")
scene("ra", "wind experiment", -656, -692, 150, "Telescope@0,0 Int_RoundTable@1.9,.3 Int_Laptop@1.9,.3,10^.76 Int_FoldingStool@2.1,1.4,5 Crate@-1.8,.7,18 Int_Toolbox@-1.8,.7,30^.96")
scene("ra", "chess lawn", -694, -600, 180, "PicnicTable@0,0 Int_Chess@0,0,90^.75 FlowerTub@2,.3 PicnicTable@5.4,1.6,24 CardSpread@5.4,1.6,24^.75")
scene("ra", "morning delivery", -655.3, -600, 85, "Crate@0,0,6 Crate@.1,.1,30^.96 Crate@1.4,.2,-14 Barrel@-1.4,.3 PalletSacks@3,.4,12")

# ------------------------------------------------------------------ Obelisk Blue: tea on the lawn, practice with an audience
scene("obelisk_boys", "lawn tea", -521.8, 424, 52, "Int_RoundTable@0,0 Int_TeaSet@0,0,20^.76 Int_GreenChair@-1.1,.3,70 Int_GreenChair@.8,.9,-40 BeachUmbrella@2.6,1.6 FlowerTub@-2.4,1.4")
scene("obelisk_boys", "gentlemen's practice", -500, 505, -78, "DuelDummy@-3,1 DuelDummy@0,1.4 DuelDummy@3,1 Bench@0,-4.4,180 Int_GreenChair@2.2,-4.3,170 FlowerTub@-1.9,-4.4*.8")
scene("obelisk_boys", "reading lawn", -648, 500, -110, "Int_WoodSofa@0,0 Int_CafeTable@0,-1.4 Int_Books@.1,-1.4,15^.5 Int_LoungeChair@-2.3,-1.2,70 FlowerTub@2,.2 FlowerTub@-2,.6*.9")
scene("obelisk_boys", "observatory lawn", -606, 592, 180, "Telescope@0,0 Int_LoungeChair@2,.8,-20 Int_LoungeChair@-2,1,25 Int_Lantern@1,1.4 FlowerBush_Blue@0,3*.9")
scene("obelisk_boys", "gatehouse tubs", -519.2, 478, 105, "FlowerTub@-1.4,0 FlowerTub@1.4,0 FlowerBush_White@0,1.1*.8 Bench@4,.1")
scene("obelisk_boys", "hedge works", -640, 452, 60, "HandCart@0,0 Bush_B@2.3,.6*.8 Bush_B@3.5,.3*.7 Int_Bucket@1.4,-.9 Int_Ladder@4.6,1.3,20")

# ------------------------------------------------------------------ the girls' dorm: gardens, lake and company
scene("obelisk_girls", "garden table", -153.1, 853.3, 150, "PicnicTable@0,0 Int_TeaSet@0,.2,90^.75 FlowerBush_White@2.4,.8*.9 FlowerBush_White@-2.3,1*.8 FlowerBush_White@.2,2.8")
scene("obelisk_girls", "lawn picnic", -216, 858, 170, "PicnicBlanket@0,0 Int_Basket@.4,.5,20^.05 Int_Ball@2.2,-.6 Int_Ukulele@-1.7,.2,40 BeachUmbrella@2.4,1.4",
      [who("Emi Hoshino", (-.8, -1.7, 160), F, "obelisk", FAIR, "We said no cards at the picnic. Then someone saw a butterfly token.",
           "The lake is best before class, when even the swans are half asleep.", "Take a rice cracker. Take two, Mindy counted wrong.")])
scene("obelisk_girls", "parasol terrace", -168, 944, 200, "BeachUmbrella@0,0 Int_CafeTable@0,-1.1 Int_Goblets@0,-1.1^.5 Int_CafeChair@-1.1,-1,80 Int_CafeChair@1.05,-1.3,-100 FlowerTub@2.2,.3 FlowerTub@-2.2,.6*.85")
scene("obelisk_girls", "potting corner", -154, 902, 100, "HandCart@0,0 FlowerTub@2.6,.4 FlowerTub@3.5,-.4*.8 FlowerTub@3.8,.8*.9 PalletSacks@-3,.4,10 Int_Bucket@1.6,-1")
scene("obelisk_girls", "lake bench", -127, 831, 62, "Bench@0,0 FlowerBush_Blue@2,.4*.8 StoneLantern@-1.7,.3")
scene("obelisk_girls", "after the swim", -142, 860, 60, "BeachTowel@0,0,90 BeachTowel@1.3,.2,84 Int_Lifebuoy@3,.8 TowelRack@-1.9,.6,10")

# ------------------------------------------------------------------ duel gym: sweat, water and spectators
scene("gym", "practice corner", 655, -655, 150, "DuelDummy@-2.5,0 DuelDummy@0,.3 DuelDummy@2.5,0 Bench@0,-4.6,180 TrashBin@2,-4.7 Int_Bucket@-1.6,-4.4",
      [who("Mika Tendo", (-1.2, -2.6, 180), G, "obelisk", BLUE, "Draw, step, throw. The dummy has never once dodged. I still check.",
           "Coach says strong wrists, calm eyes. I have one of them.", "Take the left stand. The right one looks at you funny.")])
scene("gym", "lunch table", 629, -675, 40, "PicnicTable@0,0 CardSpread@0,.3,80^.75 Int_Basket@2,.4,20 TrashBin@-2,1.2")
scene("gym", "stretching lawn", 636, -697, 100, "BeachTowel@0,0,90 BeachTowel@1.7,.1,88 BeachTowel@3.4,-.1,93 Int_Ball@-1.4,.4 Crate@-2.4,1.1,14 Int_Radio@-2.4,1.1,20^.96",
      [who("Coach Ishida", (1.7, -2.2, 180), M, "white", BLACK, "A duel is ninety minutes standing. Your legs lose before your deck does.",
           "Breathe in on the draw. Out on the attack. Not the other way, you will faint.", "Ten laps round the gym, then we talk about your side deck.", scale=1.05)])
scene("gym", "water station", 736, -690, 60, "Crate@0,0,5 Int_Bucket@.1,.1^.96 Crate@1.5,.2,-12 Int_Bucket@-1.1,-.2 Int_PlasticChair@3,.2,20 Int_PlasticChair@4,.5,-15 Barrel@-1.8,.6")
scene("gym", "court stand", 734, -764, -65, "Bench@-2.6,0 Bench@0,.2 Bench@2.6,0 HayBales@-1.4,2.4 HayBales@1.6,2.6,8 TrashBin@4.4,.3")
scene("gym", "team kit drying", 744, -722, -70, "LaundryLine@0,0 LaundryLine@.4,2.4,-4 Int_Basket@1.9,-1.4,15 Bench@-4,.4,12")
scene("gym", "road-side board", 612, -745, 180, "NoticeBoard@0,0 FlowerTub@2,.2*.9 Bench@-3,.5,14")

# ------------------------------------------------------------------ beach
scene("beach", "picnic table", 946, -522, 20, "PicnicTable@0,0 Int_Basket@.3,.6,20^.75 Int_Ball@-1.8,-1.2 Crate@2,1,16")
scene("beach", "umbrella for two", 1000, -480, 100, "BeachUmbrella@0,0 BeachChair@-1.6,-.4,8 BeachChair@1.6,-.3,-10 Int_Ball@.3,-2.4 Int_Basket@2.7,.6,15")
scene("beach", "radio towels", 862, -640, 100, "BeachUmbrella@0,.4,10 BeachTowel@-1.5,-.3,90 BeachTowel@1.4,-.6,84 Int_Radio@.4,-1.1,20 Int_Boots@-2.7,.5,50")
scene("beach", "bonfire", 857.5, -663, 100,
      "Fire@0,0 Stump_A@2.7,.3,10*.8 Stump_A@1.1,2.6,60*.75 Stump_A@-1.7,2.2,20*.85 Driftwood_A@-2.9,-.7,82*.6 Stump_A@.8,-2.7,120*.8 LogPile@5.4,2.5,80")
scene("beach", "sandcastle", 881.6, -587.8, 78, "Sandcastle@0,0 Int_Bucket@1.6,.3 Sandcastle@-2,.9,70*.7 BeachTowel@2.9,1.2,20",
      [who("Kota Mugi", (.1, 1.6, 0), M, "slifer", BROWN, "Castle of the Tide King. Zero attack, enormous defense.",
           "The east tower fell at noon. We do not speak of the crab.", "Walls first, moat second, victory speech third.", scale=0.96)])
scene("beach", "surf corner", 922, -556, 160, "Surfboards@0,0 BeachTowel@-1.9,-1,80 BeachTowel@2,-1.1,100 Crate@2.6,.8,10 Int_LifeJacket@2.6,-.3",
      [who("Taiyo Nagase", (-.2, -1.6, 170), M, "obelisk", FAIR, "Waves are like opponents. Small, small, small, then the big one.",
           "I waxed the board and my deck box. Only one was a mistake.", "Water is warm till the second buoy. After that it is brave.")])
scene("beach", "cold drinks", 838, -540, 150, "MarketStall_Fruit@0,0 Int_PlasticChair@-2,-2.6,-37 Int_PlasticChair@-3.2,-2.3,29 Int_CafeTable@-2.6,-3.4 Crate@3.1,.8,8 BeachUmbrella@-4.4,-3.4 TrashBin@3.2,-1")
scene("beach", "stranded boat", 812.5, -692, 140, "BeachedBoat@0,0 Int_Lifebuoy@2.7,.6 RopeCoil@-3.6,1,30 Int_Boots@2.8,-.6,20")
scene("beach", "driftwood seat", 941.4, -564, 145, "Driftwood_A@0,0*.8 Driftwood_A@2.8,1.2,70*.6 Int_Shell@.4,-1.1 Int_Shell@.8,-1.3,50*1.3 Int_Basket@-2.5,-.2,20")
scene("beach", "north cove towels", 970, -520, 130, "BeachUmbrella@0,0 BeachChair@1.5,-.2,-12 BeachTowel@-1.4,-.5,92 Surfboards@3.6,1,10")
scene("beach", "south strand camp", 770, -742, 170, "BeachUmbrella@0,0 BeachTowel@1.4,-.4,86 Int_Basket@-1.1,-.5,25 Int_Ukulele@-1.5,.4,30 Driftwood_A@-.4,-3.4,6*.8")

# ------------------------------------------------------------------ hot springs
scene("hotsprings", "towel corner", 1046, 317, -40, "TowelRack@0,0 TowelRack@2.1,.3,-12 Int_Basket@.9,-.8,20 Int_Stool@-1.6,-.2 StoneLantern@3.9,.3")
scene("hotsprings", "cooling bench", 1040, 306, -60, "Bench@0,0 StoneLantern@1.7,.2 FlowerBush_White@-1.9,.4*.8 Rock_B@-3.4,.9,30*.6")
scene("hotsprings", "tea under the pines", 1072, 298, 0, "Int_LowTable@0,0 Int_TeaSet@0,0,15^.51 Int_Pillows@-1.1,.1,90 Int_Pillows@1.1,0,85 StoneLantern@1.9,1.4 FlowerBush_Red@-2,1.4*.7")
scene("hotsprings", "firewood for the baths", 1114, 316, 100, "LogPile@0,0,90 LogPile@2.4,.3,86 Stump_A@-2.4,-.3*.85 HandCart@-1,-3,20")
scene("hotsprings", "wild spring", 1034, 338, 60, "Rock_B@-1.7,.4,20*.6 Rock_B@1.4,.9,110*.55 Rock_B@.2,-1.4,80*.5 Fern_A@3,-.4 Fern_A@-2.8,-1.2*.8 Int_Bucket@-.9,-2.1")

# ------------------------------------------------------------------ forest: shrine, woodcutters, camp
scene("forest", "shrine offerings", 710.4, 345.3, -40, "StoneLantern@-4,-.3 StoneLantern@3.4,.3 FlowerTub@1.4,.2*.7 Int_LowTable@-1.3,.9 Int_Goblets@-1.3,.9^.51")
scene("forest", "woodcutters", 462.1, 135.6, 5, "LogPile@0,0 LogPile@.3,2.7,6 Stump_A@-2.7,-.4 Int_Lantern@-2.7,-.4^.54 Stump_A@2.9,-1.6,60*.9 HandCart@4.6,1.6,70 Driftwood_A@-3.4,2.6,70",
      [who("Isao Takagi", (-1.4, -1.5, 20), M, "white", GREY, "I only take what fell. The forest keeps the count, and so do I.",
           "Hear that? Then it is a bird. Hear nothing? Then walk faster.", "The dorm stoves eat a cart a week. The red one eats two.", scale=1.04)])
scene("forest", "scout camp", 561.8, 94, -50, "Fire@0,0 Stump_A@-1.9,.8,30*.8 Stump_A@1.8,1,80*.8 PicnicBlanket@.2,3.3,4 Crate@2.7,3,14 Int_Lantern@2.7,3^.96 Int_Boots@-1.8,3.4,30")
scene("forest", "bug collectors' stump", 677, 270, 0, "Stump_A@0,0 Int_Magnifier@0,.1,90^.49 Int_Basket@1.2,.2,20 Crate@-1.6,.6,18 Int_Books@-1.6,.6,30^.96")
scene("forest", "fallen giant", 520, 30, 85, "Driftwood_A@0,0,5*1.3 Stump_A@4.2,.3 Cairn@-4,-.4*.8 Fern_A@1.2,1.6 Fern_A@-1.6,1.5*.8")

# ------------------------------------------------------------------ Millbrook: flour, hay and washing lines
scene("millbrook", "washing between the houses", 384, 42, 180, "LaundryLine@0,0 Int_Basket@1.7,-1.5,20 Int_FoldingStool@-1.6,-1.6,10")
scene("millbrook", "flour for the road", 323.6, 14, 150, "HandCart@0,0 PalletSacks@2.6,.6,8 PalletSacks@-3,.7,-14 Barrel@4.1,.7")
scene("millbrook", "village stall", 346.5, 36.1, -25, "MarketStall_Fruit@0,0 Crate@3.1,.6,12 Int_Basket@3.1,.6,20^.96 Barrel@3.2,-.7 Bench@-4.2,-.4,12")
scene("millbrook", "hay meadow", 336.8, -13.5, 15, "HayBales@0,0 HayBales@3.2,1.3,40 HayBales@-2.7,2,-20 Fence_Wood@0,4.4 Fence_Wood@4,4.5,-4 Fence_Wood@-4,4.3,3")
scene("millbrook", "chopping block", 414, 16, -90, "LogPile@0,1.2 Stump_A@-.4,-1.4*.85 Int_Basket@1.6,-.8,20 Barrel@-2.2,1")
scene("millbrook", "bean garden", 404, 46, 200, "VegBed@0,0 VegBed@0,2.4,4 VegBed@3.9,.6,8 Int_Bucket@2,-.9 Fence_Wood@0,4.4")
scene("millbrook", "green table", 344, -2, 20, "PicnicTable@0,0 CardSpread@0,-.3,86^.75 Int_Ball@2.1,-1 FlowerTub@-2.2,1")

# ------------------------------------------------------------------ Willow Pond: quiet people, quiet water
scene("willow_pond", "washing by the pond", 172, -518, 180, "LaundryLine@0,0 Int_Basket@1.8,-1.5,10 FlowerBush_White@-3.4,.6*.8")
scene("willow_pond", "bank anglers", 216.2, -522.9, 88, "FishingRod@0,0 Int_FoldingStool@1.1,1.1 Int_Bucket@1.4,.1 Stump_A@-1.8,1.2*.8")
scene("willow_pond", "pond picnic", 188.3, -551.1, 80, "PicnicBlanket@0,0 Int_TeaSet@0,.1,20^.06 Int_Basket@1.5,.5,30 FlowerBush_Yellow@-2.2,1.4*.8")
scene("willow_pond", "herb beds", 108, -546, 30, "VegBed@0,0 VegBed@3.7,.4,6 Int_Bucket@1.8,-1 Int_FoldingStool@-2.2,.2,15")
scene("willow_pond", "willow bench", 194, -532, 112, "Bench@0,0 StoneLantern@1.6,.3 FlowerBush_Blue@-1.9,.5*.8 FlowerBush_Blue@-3.1,1.1*.7")
scene("willow_pond", "cart in the lane", 184, -556, 160, "HandCart@0,0 HayBales@3,.8,10 Barrel@-2.7,.6")

# ------------------------------------------------------------------ Fisher's Cove: boats, nets, a stall
scene("fishers_cove", "boat on the sand", 624, -939.2, 95, "BeachedBoat@0,0 Int_Lifebuoy@2.9,.7 Crate@-3.9,1,20 RopeCoil@3.1,-.8")
scene("fishers_cove", "net drying", 606, -922, 90, "NetRack@0,0 NetRack@5.4,.8,10 Int_Basket@-2.6,-.4,20 Barrel@-2.9,.6")
scene("fishers_cove", "fish stall", 598, -911, 35, "MarketStall_Fish@0,0 Barrel@3,.7 Crate@-3.1,.8,10 Crate@-3.1,.8,40^.96")
scene("fishers_cove", "oilskins on the line", 588, -890, 0, "LaundryLine@0,0 Int_Boots@1.6,-1.6,30 Int_Bucket@-1.7,-1.4")
scene("fishers_cove", "boat repairs", 630, -888.5, 5, "BeachedBoat@0,0,180 LogPile@.4,3 Int_Toolbox@2.8,-.6,20 Int_Ladder@-3.4,.9,30 Barrel@3.4,.7")
scene("fishers_cove", "shore fire", 605.1, -933.3, -175, "Fire@0,0 Stump_A@-2,.9,40*.8 Stump_A@1.7,1.4,10*.8 Driftwood_A@.2,-2.6,8*.7 Int_Basket@-1,2,20")
scene("fishers_cove", "long table", 592, -934, 40, "PicnicTable@0,0,90 Int_Bowl@0,0^.75 PicnicTable@3.4,.2,84 Int_Basket@3.3,.3,20^.75 Bench@1.6,3")

# ------------------------------------------------------------------ west cliffs: sunset people
scene("cliffs", "sunset camp", -1050, 120, -90, "Fire@0,0 Stump_A@-1.9,1,20*.8 Stump_A@1.9,1.1,70*.8 PicnicBlanket@.1,3.4,5 Int_Lantern@2.4,2.6 Crate@-2.6,3,14",
      [who("Ren Aizawa", (-.4, 1.9, 0), M, "obelisk", BLACK, "Every evening the sun loses on the same turn. Beautiful play, though.",
           "Stay back from the edge. The wind up here has a mean combo.", "I came to think about my deck. I have thought about dinner."),
       who("Sora Kirishima", (1.2, -1.8, 190), G, "slifer", BROWN, "The fire is legal. I asked a seagull.",
           "You can see tomorrow's weather from here, if you know how to guess.", "Best seat on the island and nobody charges for it.")])
scene("cliffs", "sunset table", -1041.5, 172.8, -115, "PicnicTable@0,0 Int_Basket@.2,.3,30^.75 FlowerBush_Yellow@2.3,1.3*.8")
scene("cliffs", "whale lookout", -1073, 162, -90, "Telescope@0,0 Int_FoldingStool@1.3,.7 Int_WhaleStatue@-2,.8,20*.8 Bench@3.6,.5,-8")
scene("cliffs", "cliff picnic", -894, 280, 180, "PicnicBlanket@0,0 Int_Basket@1.5,.4,20 FlowerBush_Red@-2.2,.9*.8")
scene("cliffs", "cairns", -1078, 128, -90, "Cairn@0,0 Cairn@1.9,.8*.7 Cairn@-1.4,1.6*.55")

# ------------------------------------------------------------------ volcano: a survey and a hard climb
scene("volcano", "survey camp", 936, 523.9, -143, "Crate@0,0,10 Int_Laptop@0,0,190^.96 Crate@1.5,.4,-8 Barrel@-1.4,.5 Int_Boots@.4,-1.2,20 Telescope@-2.9,-.6 Int_Toolbox@2.6,-.4,20",
      [who("Professor Kuroda", (.2, 1.4, 0), M, "white", GREY, "The mountain hums in B flat. When it changes key, we leave.",
           "My instruments say safe. My eyebrows remember otherwise.", "Sample forty-one. Warm, black and slightly offended.", scale=1.03)])
scene("volcano", "hikers' stumps", 1063.4, 618.2, 75, "Stump_A@0,0*.8 Stump_A@1.7,.7,50*.8 Int_Lantern@.9,1.6 Cairn@-1.9,.6*.9")
scene("volcano", "sea view bench", 913.1, 682.3, 85, "Bench@0,0 Cairn@1.9,.2*.8")
scene("volcano", "last flat rest", 1102.8, 539, 90, "Bench@0,0 StoneLantern@1.6,.2 Cairn@-1.9,.3")
scene("volcano", "ash cairns", 879.6, 640.2, -28, "Cairn@0,0 Cairn@1.6,.9*.7")
scene("volcano", "supply drop", 1017.3, 643.3, 175, "Crate@0,0,14 Crate@1.4,.2,-6 Barrel@-1.2,.3 RopeCoil@.4,-1.6")
scene("volcano", "lower trail marker", 1093.7, 420.6, 80, "Cairn@0,0*1.1 StoneLantern@1.5,.4 Bench@-2,.4,-8")

# ------------------------------------------------------------------ abandoned dorm: do not enter, say the boards
scene("abandoned", "closed gate", 885.5, -53.5, -90, "Barricade@0,0,4 Barricade@3.3,.9,-24 Int_WetFloor@1.4,-1.2,20")
scene("abandoned", "left luggage", 902, -48, 200, "Int_Suitcase@0,0,30 Int_Suitcase@1.5,.6,100 Int_Boots@-.9,-1.2,50 Int_Lantern@.6,-.8 Int_Frame@-1.4,.5,20")
scene("abandoned", "ghost hunters", 868, -80, 60, "PicnicBlanket@0,0 Crate@2.1,.4,12 Int_Camera@2.1,.4,30^.96 Int_Lantern@-1.6,-.4 Int_Radio@-1.7,.6,40",
      [who("Makoto Yuge", (1.1, -1.7, 0), M, "ra", BLUE, "Third night, no ghosts. One owl, very rude.",
           "The camera only fails when something moves. That is evidence.", "We are not scared. We are sitting near the road by coincidence."),
       who("Ayame Tsukino", (-.9, -1.9, 20), F, "slifer", BLACK, "Someone keeps lighting that window. It is not on any class list.",
           "Do not go in alone. Do not go in with Makoto either.", "I brought salt, a torch and a trap card. One of them must work.")])
scene("abandoned", "thrown-out furniture", 906, -92, 20, "Int_OldBed@0,0,20 Int_WoodChair@1.7,.4,130 Int_GrandfatherClock@-1.8,.8,14 Crate@2.8,1.2,30 Int_Books@.9,-1.6,60")
scene("abandoned", "someone still brings flowers", 975, -24, 210, "StoneLantern@0,0 FlowerBush_White@1.1,.3*.7 FlowerBush_White@-1,.4*.6 Cairn@.2,1.4*.7")

# ------------------------------------------------------------------ Volcano Falls and the lake
scene("waterfall", "falls bench", 331, 908, -120, "Bench@0,0 StoneLantern@1.6,.3 Fern_A@-1.9,.7 Fern_A@-3.8,-.3*.8")
scene("waterfall", "spray picnic", 342, 916, -100, "PicnicTable@0,0 Int_Basket@0,.4,20^.75 FlowerBush_Blue@2.3,.6*.8")
scene("waterfall", "painter's place", 348, 893, 110, "Int_FoldingStool@0,0 Crate@1.1,.3,10 Int_Postcards@1.1,.3,8^.96 Int_Basket@-1.1,.3,20",
      [who("Chika Arisu", (-.2, -1.1, 0), G, "ra", RED, "The water never holds a pose, so I paint the rocks and guess.",
           "Blue, blue, a little green, then lunch.", "Stand there. No, there. Now you are for scale.")])
scene("lake", "angler", 33.3, 617.9, -168, "FishingRod@0,0 Int_FoldingStool@1.2,1.1 Int_Bucket@1.4,.1 Crate@-1.7,1.3,12",
      [who("Heizo Nomura", (-.5, 1.3, 0), M, "white", GREY, "The big one is called Chancellor. He also never comes when called.",
           "Lake fish are patient. They were here before the school.", "Cast, wait, wait, lose. Good training for you lot.")])
scene("lake", "north shore table", 130, 945, 0, "PicnicTable@0,0 Int_Chess@0,.2,90^.75 FlowerBush_White@2.2,1*.8")
scene("lake", "south shore table", 93.1, 613.5, 168, "PicnicTable@0,0,20 Int_Basket@0,.3,20^.75 TrashBin@2.3,.8 Bench@-3.6,.6,12")
scene("lake", "quiet corner", -27, 885.6, -135, "Bench@-1.7,0,-12 Bench@1.7,0,12 StoneLantern@0,.4 StoneLantern@3.6,.1 FlowerBush_Blue@-3.6,.4*.8 FlowerBush_Blue@-4.6,.1*.7 FlowerBush_Blue@.1,1.6*.9")
scene("lake", "canoe landing", -78, 752, 90, "BeachedBoat@0,0,80 Int_LifeJacket@2.2,.6 Crate@-2,1.4,14 Stump_A@2.7,2.2*.8")
scene("lake", "arrival bench", -131, 716, 40, "Bench@0,0 StoneLantern@-1.6,.3 FlowerBush_Blue@1.9,.4*.8 PicnicBlanket@.4,-3.6,8")
scene("lake", "shore cairns", -84, 790, 80, "Cairn@0,0 Cairn@1.7,.6*.7 Driftwood_A@-3,.4,12*.7")

# ------------------------------------------------------------------ along the roads
scene("main_road", "fruit stall on the harbour road", -96.7, -773.7, 107, "MarketStall_Fruit@0,0 Crate@3.1,.7,15 Int_Basket@3.1,.7,20^.96 Bench@-4.4,.2,14 FlowerTub@-6.1,.4")
scene("main_road", "halfway rest", -26.5, -649.9, -132, "PicnicTable@0,0 TrashBin@2.2,.8 Bench@-3.8,1.2,20 StoneLantern@-5.6,1.4")
scene("main_road", "broken-down cart", 35.6, -535.1, 80, "HandCart@0,0,8 PalletSacks@2.4,1,30 Int_Toolbox@-1.4,-1,20 Barrel@3.7,.4")
scene("main_road", "school notice", 27.7, -358.3, -66, "NoticeBoard@0,0 FlowerBush_Red@2.2,.5*.8 FlowerBush_Red@-2.1,.6*.7 StoneLantern@3.6,.2")
scene("main_road", "hill bench", -27.4, -221.4, 79, "Bench@0,0 FlowerTub@1.7,.2 FlowerTub@-1.7,.3*.85 Int_Basket@.2,1.2,20")
scene("to_slifer", "hay on the verge", -210.7, -78.8, 13, "HayBales@0,0 HayBales@3,.7,50 Fence_Wood@-3.8,1 Fence_Wood@-7.8,1.2,-4")
scene("to_slifer", "crossroads duel", -393.8, -159.1, -162, "DuelDummy@-3,0,90 DuelDummy@3,0,-90 Stump_A@0,2.4*.8 Crate@1.6,2.6,16")
scene("to_slifer", "roadworks", -578.6, -203.3, 12, "Barricade@0,0,5 PalletSacks@2.6,1,12 HandCart@-3.6,1.2,-10 Int_WetFloor@1.8,-.2,10 Int_Toolbox@2.4,2.4,30")
scene("to_slifer", "red dorm milestone", -793.0, -253.5, -174, "Cairn@0,0 Bench@2.6,.4,-8 FlowerBush_Red@-1.9,.5*.8")
scene("to_slifer", "laundry shortcut", -933.6, -252.1, 4, "LaundryLine@0,0,4 Int_Basket@-1.8,-1.5,20 Stump_A@3.4,.3*.8")
scene("to_ra", "wild flower stop", -524.1, -291.8, 72, "Bench@0,0 FlowerBush_Yellow@2,.4*.9 FlowerBush_Yellow@3.1,1*.7 FlowerBush_White@-2,.5*.8")
scene("to_ra", "survey stakes", -556.6, -429.2, -114, "Telescope@0,0 Crate@1.6,.6,12 Int_Clipboard@1.6,.6,20^.96 Int_FoldingStool@-1.4,.8,10")
scene("to_ra", "log for two", -614.5, -523.8, 66, "Driftwood_A@0,0,6*.9 Stump_A@2.9,.8*.75 Int_Basket@-2.7,.3,20")
scene("to_obelisk", "topiary delivery", -245.5, 140.4, 129, "HandCart@0,0,-6 FlowerTub@2.6,.4 FlowerTub@3.7,.8*.8 FlowerTub@4.4,-.2*.9")
scene("to_obelisk", "blue garden seat", -335.8, 273.3, -50, "Int_WoodSofa@0,0 FlowerBush_Blue@2.3,.4*.8 FlowerBush_Blue@-2.3,.4*.8 StoneLantern@3.7,-.1")
scene("to_obelisk", "roadside rehearsal", -448.5, 374.1, 132, "DuelDummy@0,0 DuelDummy@2.6,.6,-14 Bench@-3.4,.8,30 Int_VaseA@-3.4,.8^.45")
scene("to_girls", "lake view table", -81.9, 418.4, -77, "PicnicTable@0,0,14 Int_Basket@0,.2,30^.75 FlowerBush_White@2.2,1*.8")
scene("to_girls", "ribbon tubs", -128.8, 571.8, 102, "FlowerTub@0,0 FlowerTub@1.4,.3*.8 Bench@-2.2,.3,-8")
scene("to_girls", "sketching spot", -144.3, 711.3, -81, "Int_FoldingStool@0,0 Crate@1.1,.4,10 Int_Postcards@1.1,.4,8^.96 PicnicBlanket@-2.4,.8,-10")
scene("to_abandoned", "last lantern", 720.9, -55.5, -1, "StoneLantern@0,0 Cairn@1.5,.4*.7 Driftwood_A@-2.9,1,10*.8")
scene("to_abandoned", "woodland camp", 463.9, -21.3, 179, "Fire@0,0 Stump_A@-1.8,.9,20*.8 Stump_A@1.8,.7,50*.8 LogPile@.6,4,4")
scene("to_abandoned", "trail head", 243.3, 43.9, 171, "NoticeBoard@0,0 Bench@2.7,.4,-10 TrashBin@-1.8,.2")
scene("to_abandoned", "warning on the road", 820.9, -65.9, -166, "Barricade@0,0,-10 Int_Lantern@1.8,.2 Crate@-2.1,.5,24")
scene("to_gym", "joggers' stop", 271.5, -968.5, 30, "Bench@0,0 Int_Bucket@1.4,.1 Crate@2.3,.4,10 Int_Ball@-1.6,-.2")
scene("to_gym", "hurdles", 413.5, -893.9, -146, "HayBales@-3,0 HayBales@0,.3,4 HayBales@3,0,-5 Int_BaseballBat@4.8,.2")
scene("to_gym", "sea picnic", 544, -807.6, -146, "PicnicBlanket@0,0 BeachUmbrella@1.8,.8 Int_Basket@-1.5,.3,20 FlowerBush_Yellow@3.4,1.3*.8")
scene("to_springs", "coast bench", 877.4, -455.8, -128, "Bench@0,0 FlowerBush_White@1.9,.4*.8 FlowerBush_White@-1.9,.6*.7 FlowerBush_Yellow@2.9,1*.7")
scene("to_springs", "travellers' table", 961.3, -270.7, 41, "PicnicTable@0,0 StoneLantern@2.1,.7 Int_Suitcase@-2,.6,70")
scene("to_springs", "creek stumps", 1033.8, -81.2, -99, "Stump_A@0,0*.8 Stump_A@1.7,.6,40*.75 Stump_A@-1.6,.8,80*.85 Int_Lantern@.7,1.5")
scene("to_springs", "bath-goers' bench", 1043.2, 138.8, 86, "Bench@0,0 TowelRack@2.6,.6,-10 StoneLantern@-1.7,.2 Rock_B@-3.6,.8,30*.6")
scene("volcano_trail", "trail camp", 1107.7, 616.8, -77, "Fire@0,0 Stump_A@1.9,.8*.8 Barrel@-1.8,.8 Crate@-2.3,1.9,12")
scene("forest_trail", "fern hollow", 755.6, 108.7, -10, "Stump_A@0,0*.85 Fern_A@1.9,.4 Fern_A@3.9,1.1*.8 StoneLantern@-1.7,.6")
scene("forest_trail", "mushroom pickers", 588.1, 96.8, 178, "Int_Basket@0,0,10 Int_Basket@.7,.4,60 Driftwood_A@2.8,.8,12*.8 Int_FoldingStool@-1.2,.3,20")
scene("forest_trail", "ranger's bench", 335.3, 322.3, -78, "Bench@0,0 LogPile@3.2,1,8 Int_Lantern@-1.4,.1")
scene("forest_trail", "lakeward stones", 235.0, 514.7, 118, "Cairn@0,0 Cairn@1.6,.6*.6 FlowerBush_Blue@-1.8,.6*.7")
scene("to_cliffs", "windbreak", -758.7, 378.5, -149, "HayBales@0,0 Bench@-3,.2,-10 Fence_Wood@.4,1.8")
scene("to_cliffs", "kite meadow", -901.6, 287.8, 50, "PicnicBlanket@0,0 Int_Ball@1.9,-.3 FlowerBush_Yellow@-2.2,.8*.8 Stump_A@2.4,1.3*.75")
scene("to_cliffs", "lantern before the cliffs", -996.2, 197.2, -140, "StoneLantern@0,0 Bench@1.9,.4,-6 Cairn@-1.6,.5*.6")
scene("to_heliport", "freight verge", -103.6, -930.9, -93, "Barrel@0,0 Barrel@.8,.2 Crate@2.1,.3,12 Crate@3.5,.5,-10 PalletSacks@-1.8,.5,14")
scene("pond_lane", "village sign", 94.0, -506.0, -107, "NoticeBoard@0,0 FlowerTub@1.9,.2 HayBales@-3.2,.8,8")
scene("pond_lane", "honesty table", 145.5, -493.2, -115, "Int_CafeTable@0,0 Int_Basket@-.1,0,10^.5 VegBed@.4,2.2 Int_Bucket@1.2,.2")
scene("cove_lane", "net menders", 506.4, -893.0, 156, "NetRack@0,0 Int_FoldingStool@.4,-1.6,180 Int_Basket@1.6,-1.4,20 Barrel@-2.6,.5")
scene("main_road", "practice field", 452.8, -446.5, 30,
      "DuelDummy@-3.4,-1.6,90 DuelDummy@3.4,-1.6,-90 DuelDummy@-3.4,1.6,90 DuelDummy@3.4,1.6,-90 Bench@0,-5,180 Bench@0,5 FlowerBush_Red@-2.2,5.2*.8 FlowerBush_Red@2.2,5.2*.8")
scene("to_girls", "the orchard", -452.8, 646, 0,
      "BroadTree_C@-7.5,-5*.9 BroadTree_C@-2.5,-5,70*.9 BroadTree_C@2.5,-5,140*.9 BroadTree_C@7.5,-5,30*.9 BroadTree_C@-7.5,0,200*.9 BroadTree_C@-2.5,0,310*.9"
      " BroadTree_C@2.5,0,100*.9 BroadTree_C@7.5,0,250*.9 BroadTree_C@-7.5,5,20*.9 BroadTree_C@-2.5,5,160*.9 BroadTree_C@2.5,5,220*.9 BroadTree_C@7.5,5,280*.9"
      " Crate@0,-2.4,10 Int_Basket@0,-2.4,20^.96 Crate@1.6,-2.2,-14 Fence_Wood@-6,-8 Fence_Wood@-2,-8 Fence_Wood@2,-8 Fence_Wood@6,-8")

# ------------------------------------------------------------------ the far ends of the paving: quay and academy terrace
scene("harbor", "east container yard", 172, -1046, 180, "Container_Yellow@0,0,4 Container_Blue@.8,3.1,-3 Container_Red@8.2,.6,86 Crate@-4.6,.4,12 Crate@-4.5,.5,-18^.96 Barrel@-4.4,-1.1 Barrel@-5.1,-1.2")
scene("harbor", "carts waiting for the boat", 214, -1078, -30, "HandCart@0,0 HandCart@3.6,.6,-14 PalletSacks@-2.8,.8,10 PalletSacks@-4.4,.6,-8 Int_Suitcase@1.8,-1.4,70")
scene("harbor", "lookout on the east quay", 262, -1106, 20, "Bench@-1.5,0,8 Bench@1.5,0,-8 Telescope@0,-1.9 FlowerTub@3.6,.3 TrashBin@-3.4,.2")
scene("harbor", "rope store", 236, -1040, 160, "RopeCoil@0,0 RopeCoil@1.7,.2,60 RopeCoil@.9,1.6,130 Buoy@3.6,.8 Buoy@4.3,.1,40 Crate@-1.8,.7,20 NetRack@-6,.4,-6")
scene("harbor", "boats out of the water", -150, -1096, 40, "BeachedBoat@0,0 BeachedBoat@.6,3,6 Int_Ladder@-3.6,.4,20 Int_Toolbox@2.9,-.9,30 Barrel@3.4,.5 Int_Bucket@2.7,1.6")
scene("harbor", "west quay stores", -164, -1056, 90, "PalletSacks@0,0 PalletSacks@1.7,.1,12 PalletSacks@.8,1.6,-8 Crate@-2,.3,16 LogPile@4.6,.4")
scene("harbor", "midway tubs", 136, -1030, 180, "FlowerTub@-2.6,0 Bench@0,.1 FlowerTub@2.6,0*.9 VendingMachine@5,.6")
scene("harbor", "container alley", -162, -1036, 90, "Container_Blue@0,0 Container_Red@.4,3.2,2 Crate@4.4,2.2,20 Barrel@4.2,.6 Barrel@4.9,.4 Int_HandTruck@4.6,-1,30")
scene("academy", "west terrace garden", -128, 96, 40, "PicnicTable@0,0 PicnicTable@5,.8,16 Int_Chess@5,.8,16^.75 FlowerTub@2.5,2.6 FlowerTub@-2.4,1.2*.9 StoneLantern@2.4,-2.4")
scene("academy", "east terrace garden", 128, 100, -40, "Bench@-3,0,-30 Bench@0,.8 Bench@3,0,30 FlowerTub@-1.5,1.6 FlowerTub@1.5,1.6*.85 Int_RoundTable@0,-1.9 CardSpread@0,-1.9,14^.76")
scene("academy", "back terrace", 118, 214, -110, "FlowerTub@0,0*1.1 FlowerTub@1.3,.3*.8 FlowerTub@-1.2,.5*.9 Bench@3.4,.2,8 Bench@-3.4,.3,-8")
scene("academy", "quiet duel", -116, 206, 100, "DuelDummy@-3.6,0,90 DuelDummy@3.6,0,-90 Bench@0,3.4 FlowerTub@2,3.6*.9 Int_BaseballBat@-1.7,3.3")
scene("plaza", "west walk benches", -88, -46, 90, "Bench@-2,0 Bench@2,0 FlowerTub@0,.1 FlowerTub@4,.2*.85 FlowerTub@-4,.2*.85")
scene("plaza", "travelling bookseller", 78, -64, 180, "HandCart@0,0 Crate@2.4,.4,10 Int_Books@2.4,.4,20^.96 Crate@3.8,.5,-12 Int_Books@3.8,.5,70^.96 Int_FoldingStool@-2.4,.6,10")
scene("gym", "forecourt tubs", 640, -728, 100, "FlowerTub@-2.6,0 Bench@0,0 FlowerTub@2.6,0*.9 Bench@5.2,.2,-6 FlowerTub@7.8,0")
scene("gym", "agility course", 676, -640, 180, "HayBales@-5,0,90 HayBales@-1.6,.8,86 HayBales@1.8,0,92 Barrel@4.4,.2 Barrel@5.6,1 Barrel@6.8,.2 Crate@9,.6,14")
scene("gym", "referee's table", 650, -632, 180, "Int_CafeTable@0,0 Int_Clipboard@0,0,10^.5 Int_PlasticChair@0,1 Int_PlasticChair@1.3,1.1,12 NoticeBoard@-3,1.2,-10")
scene("gym", "supporters' corner", 758, -742, -80, "Bench@0,0 HayBales@3.2,.4,-10 Int_Basket@-1.7,.1,20 BeachUmbrella@-2.8,.9")

# ------------------------------------------------------------------ the open paving: a freight yard, a market street
# and a waiting garden on the quay, a training ground round the gym. From a distance the two were empty stone.
scene("harbor", "container row west", -96, -1096, 0, "Container_Blue@0,0,2 Container_Red@0,3.4,-1 Container_Yellow@.2,6.8,1 Barrel@4.3,.4 Barrel@4.4,1.3 Barricade@5.4,4,86")
scene("harbor", "container row middle", -62, -1082, 90, "Container_Yellow@0,0,-1 Container_Blue@.3,3.4,2 Crate@4.6,.6,8 Crate@4.7,.5,28^.96 PalletSacks@4.8,2.6,-6")
scene("harbor", "tally office", -44, -1072, 180, "Int_CafeTable@0,0 Int_Clipboard@0,0,14^.5 Int_FoldingStool@.1,1.1,4 Crate@-2.2,.5,12 Int_HandTruck@2.6,.7,-20 Barricade@4.6,.4,8 Barricade@-4.6,.4,-6",
      [who("Kanji Morioka", (1.1, 1.5, 0), M, "white", BLACK, "Forty crates in, thirty-nine on the list. It is always the cards.",
           "Mind the crane. It minds nobody.", "Sign here. No, that is the shrimp.", scale=1.03)])
scene("harbor", "crane spares", 10, -1078, 0, "PalletSacks@0,0,4 PalletSacks@2.2,.3,-7 LogPile@-4,.5,4 RopeCoil@4.4,.2,60 RopeCoil@6.2,.8,10 Int_Toolbox@5.1,-1.2,30")
scene("harbor", "market street fruit", 62, -1048, 90, "MarketStall_Fruit@0,0 Crate@3.1,.5,9 Int_Basket@3.1,.5,30^.96 Crate@-3.2,.7,-12 FlowerTub@4.9,.2",
      [who("Natsu Oda", (.1, 1.5, 0), F, "white", BROWN, "Peaches from the ferry, plums from the hill behind Ra.",
           "Take one for the road up. It is longer than it looks from the deck.", "A Slifer paid me in fusion material once. It was a plum.")])
scene("harbor", "market street bread", 62, -1058, 90, "MarketStall_Bread@0,0 Crate@-3.1,.4,6 Int_Basket@-3.1,.4,-16^.96 TrashBin@3.2,.2 PalletSacks@-5,.9,14")
scene("harbor", "market tables", 52, -1052, 0, "BeachUmbrella@0,0 Int_CafeTable@0,-1.1 Int_CafeChair@-1.1,-1,85 Int_CafeChair@1.1,-1.2,-95 BeachUmbrella@0,-5.2,30 Int_CafeTable@0,-6.3 Int_TeaSet@0,-6.3,20^.5 Int_CafeChair@-1.1,-6.4,92 Int_CafeChair@1.1,-6.2,-88")
scene("harbor", "waiting garden north", 74, -1030, 0, "FlowerTub@-6,0 Bench@-3.6,0,2 FlowerTub@-1.2,0*1.1 Bench@1.2,0,-2 FlowerTub@3.6,0 Bench@6,0,3 FlowerTub@8.4,0*1.1")
scene("harbor", "waiting garden south", 62, -1075, 180, "FlowerTub@-5,0*1.1 Bench@-2.6,.1,-3 FlowerTub@0,0 Bench@2.6,.1,3 FlowerTub@5,0*1.1 Int_Suitcase@-4,-.9,30")
scene("harbor", "chandler's corner", 20, -1064, 0, "NetRack@0,0,4 Int_Lifebuoy@3.5,.1 Int_LifeJacket@4.2,.3,20 Crate@5.4,.3,10 RopeCoil@7,.2,40 Buoy@8.8,.6 Barrel@-3.4,.3")
scene("harbor", "boat on the hard", 76, -1092, 100, "BeachedBoat@0,0 Int_Toolbox@3,.6,24 Int_Bucket@3.4,-.5 Int_Ladder@-3.2,.8,80 Crate@3.9,1.6,-8")
scene("harbor", "quay planters west", -44, -1112, 0, "FlowerTub@-7,0 FlowerTub@0,0*1.1 FlowerTub@7,0 Bench@-3.5,.1 Bench@3.5,.1 TrashBin@5.6,.2")
scene("harbor", "ferry line", 84, -1084, 0, "Barricade@-6,0 Barricade@-2.8,0 Barricade@.4,0 Barricade@3.6,0 Int_Suitcase@-4.4,-1.8,20 Int_Suitcase@-1.2,-1.9,70 Int_Suitcase@2.1,-1.8,-15 NoticeBoard@7,.3,-8")
scene("harbor", "gate stacks", 60, -1010, 40, "Crate@0,0,4 Crate@1.6,.1,-9 Crate@1.6,.1,14^.96 HandCart@4.2,.4,-12 FlowerTub@-2.2,.3 FlowerTub@-3.6,.6*.85")
scene("gym", "sparring ring", 627.4, -647.2, 132,
      "HayBales@-4,3,90 HayBales@0,4.2,0 HayBales@4,3,90 HayBales@-4,-1.4,90 HayBales@4,-1.4,90 DuelDummy@-1.2,.6 DuelDummy@1.2,.8 Int_Radio@2.2,5.4,10",
      [who("Ren Kisaragi", (0, -1.6, 180), M, "slifer", BROWN, "First to three. Loser moves the hay.",
           "The dummy on the left has a better record than me. Do not tell Slifer.")])
scene("gym", "sprint lane", 706, -650, 90, "Barricade@-9,0,0 Barrel@-9,-3 Barrel@-3,-3 Barrel@3,-3 Barrel@9,-3 Barricade@9,0,0 Int_FoldingStool@-10.6,-1.4,40")
scene("gym", "weights by the wall", 640, -708, 100, "Crate@0,0,6 Barrel@1.5,.3 Barrel@2.4,.1 PalletSacks@-2.4,.5,-10 Bench@4.8,.2 Bench@7,.4,10 Int_Bucket@3.4,-.6")
scene("gym", "juice stand", 628, -716, 95, "MarketStall_Fruit@0,0 BeachUmbrella@4,.4 Int_CafeTable@4,-.8 Int_PlasticChair@3,-.8,85 Int_PlasticChair@5,-.9,-92 TrashBin@-3.2,.1",
      [who("Yui Sakamoto", (.1, 1.5, 0), F, "ra", FAIR, "Carrot and ginger. It tastes like losing a life point and gaining two.",
           "Half price after a loss. Business is very good.")])
scene("gym", "spectator arc", 722, -668, 200, "Bench@-6,1.4,-22 Bench@-3,.4,-10 Bench@0,0 Bench@3,.4,10 Bench@6,1.4,22 FlowerTub@-8.2,2.4 FlowerTub@8.2,2.4")
scene("gym", "tournament entry", 656, -744.5, 204, "NoticeBoard@0,0 Int_CafeTable@3,0 Int_Clipboard@3,0,20^.5 Int_PlasticChair@3,1,3 Barricade@6,.2,-6 Barricade@9.4,.3,6 FlowerTub@-2,.1")
scene("gym", "south planters", 654, -776, 20, "FlowerTub@-6,0 Bench@-3.4,.1 FlowerTub@-.8,0 Bench@1.8,.1 FlowerTub@4.4,0 PicnicTable@8.4,.6,12")
scene("gym", "relay kit", 744, -660, 130, "HandCart@0,0,8 Int_Ball@2.4,.1 Int_Ball@2.9,.6 Int_BaseballBat@3.4,-.2,30 Crate@-2.6,.2,12 Barrel@-3.8,.5 HayBales@5.4,.6,80")
scene("ra", "orchard rows", -712, -664, -25, "VegBed@0,0 VegBed@0,3 VegBed@4.2,0 VegBed@4.2,3 VegBed@8.4,0 VegBed@8.4,3 Int_Basket@-2.4,1,20 HandCart@11.6,1.4,80")
scene("ra", "lawn seminar", -640, -632, -60, "NoticeBoard@0,1.6 Int_PlasticChair@-2,-1.6,180 Int_PlasticChair@-.7,-1.8,180 Int_PlasticChair@.7,-1.8,180 Int_PlasticChair@2,-1.6,180 Int_PlasticChair@-1.3,-3.2,180 Int_PlasticChair@.1,-3.3,180 Int_PlasticChair@1.5,-3.2,180",
      [who("Tetsuo Arakawa", (1.7, .9, 0), M, "ra", BLACK, "Today: why ninety percent sure is not sure. Sit anywhere.",
           "The wind took my notes. The wind has a good grasp of probability.")])
scene("ra", "drive tubs", -628, -606, 60, "FlowerTub@-4,0 FlowerTub@4,0 Bench@0,.2 FlowerBush_Yellow@6.4,.5*.9 FlowerBush_Yellow@-6.4,.5*.9 StoneLantern@2.2,.6")
scene("obelisk_girls", "rose arbour walk", -196, 830, 180, "FlowerBush_Red@-5,0*.9 FlowerBush_White@-2.5,.3*.9 Bench@0,.2 FlowerBush_White@2.5,.3*.9 FlowerBush_Red@5,0*.9 StoneLantern@6.8,.4")
scene("obelisk_girls", "croquet lawn", -236, 834, 150, "Bench@0,3 Int_Ball@-2,-1 Int_Ball@1.4,-2.2 Int_BaseballBat@.2,.6,70 BeachUmbrella@2.6,3.2 Int_CafeTable@2.6,2.1 Int_Goblets@2.6,2.1^.5 FlowerTub@-2.4,3.1")
scene("obelisk_girls", "sketching class", -214, 884, 195, "Int_FoldingStool@-1.6,0 Int_FoldingStool@0,.3 Int_FoldingStool@1.6,0 Int_Books@-2.4,.4,20 PicnicBlanket@4.4,.4 Int_Basket@4.6,.6,10^.05 FlowerBush_Blue@-4.2,.8*.8")

# ------------------------------------------------------------------ parks on the lawns let into the paving (config.LAWNS)
scene("harbor", "west green", -156, -1000, 0,
      "BroadTree_A@-14,5 BroadTree_B@-3,9*1.1 BroadTree_A@9,6,70 Bench@-8,-2 Bench@-4,-2 Bush_A@-19,-6 Bush_B@-16,-7*.8 FlowerBush_Red@-11,-2.4*.8 FlowerBush_White@-1,-2.4*.8"
      " BroadTree_B@14,-10,30 Bush_A@17,-6*.9 FlowerBush_Yellow@4,-9*.9 Rock_B@10,-13*.35")
scene("harbor", "west green edge", -157, -1021, 0, "Bush_A@-24,0*.7 Bush_B@-20,0*.7 Bush_A@-16,0,90*.7 FlowerTub@-12.5,-.2 Bush_A@-9,0,40*.7 Bush_B@-5,0*.7 Bush_A@-1,0,130*.7 FlowerTub@2.5,-.2 Bush_B@6,0,60*.7 Bush_A@10,0*.7 Bush_B@14,0,20*.7")
scene("harbor", "warehouse avenue west", -84, -1002, 0,
      "BroadTree_B@-16,-6 BroadTree_A@-6,-5,40 BroadTree_B@6,-6,80 BroadTree_A@15,-5,200 BroadTree_A@-12,8,10*1.1 BroadTree_B@1,10,60 BroadTree_A@13,9,140 PicnicTable@-1,1,12 Bush_A@-19,2*.8 Bush_B@-17,4*.7 FlowerBush_Blue@5,2*.9 FlowerBush_White@7,1.4*.8")
scene("harbor", "warehouse avenue middle", -30, -1003, 0,
      "BroadTree_A@-20,-4,25 BroadTree_B@-10,-5,160 BroadTree_A@1,-4 BroadTree_B@11,-5,75 BroadTree_B@-15,8,200*1.1 BroadTree_A@-3,9,95 BroadTree_B@9,8,20 Bench@-5,1.6 Bench@-1,1.6 TrashBin@1.2,1.7 FlowerBush_Yellow@-8,1.9*.8 FlowerBush_Red@3.4,1.9*.8 Bush_A@17,3*.8")
scene("harbor", "gate lawn", 10, -1008, 0, "BroadTree_B@-7,2,100 BroadTree_A@5,6,15 Bush_A@-2,-5*.7 Bush_B@2,-5.4*.7 Bush_A@6,-5.6,80*.7 FlowerBush_White@10,-4*.9 FlowerBush_Red@-6,-5*.9 StoneLantern@11,2")
scene("harbor", "terminal lawn west", 86, -1004, 0,
      "BroadTree_A@-13,4 BroadTree_B@-3,7,45 BroadTree_A@8,5,120 BroadTree_B@18,8,10 BroadTree_A@-8,-9,60 BroadTree_B@12,-10,170 PicnicBlanket@1,-3 Int_Basket@2,-2.8,30^.05 Bush_A@-14,-12*.7 Bush_B@-10,-14*.7 FlowerBush_Blue@5,-12*.8 FlowerBush_White@8,-14*.8")
scene("harbor", "terminal lawn east", 146, -1004, 0,
      "BroadTree_B@-14,5,33 BroadTree_A@-4,8,210 BroadTree_B@7,5,99 BroadTree_A@18,8 BroadTree_B@-8,-10,12 BroadTree_A@4,-9,70 BroadTree_B@17,-8,150 Bench@-2,0 Bench@2,0,8 FlowerTub@0,.2 Bush_B@21,1*.8 FlowerBush_Red@-17,-6*.9")
scene("harbor", "terminal garden", 141, -1072, 0,
      "BroadTree_A@-7,16 BroadTree_B@6,12,60 BroadTree_A@-6,-2,130 BroadTree_B@7,-8,20 BroadTree_A@-6,-18,90 PicnicTable@0,4,20 PicnicTable@1,-13,-14 FlowerBush_White@-1,-6*.9 FlowerBush_Yellow@2,-6.6*.8 Bush_A@11,2*.8 Bush_A@-11,8*.8 Rock_B@-1,20*.3",
      [who("Saburo Endo", (3.4, 4.4, -60), M, "white", GREY, "They laid grass over the old coal yard. Best thing on this quay.",
           "The ferry horn is the lunch bell here.")])
scene("harbor", "sea garden north", 236, -1041, 0,
      "BroadTree_B@-15,8,14 BroadTree_A@-4,10,88 BroadTree_B@8,9,190 BroadTree_A@-12,-7,44 BroadTree_B@11,-9,120 FlowerBush_Red@4,-9*.9 FlowerBush_White@6,-8*.9 FlowerBush_Red@-6,-12*.9 Bush_A@15,1*.8 Bush_B@-18,0*.8")
scene("harbor", "sea garden east", 277, -1041, 0,
      "BroadTree_A@-11,9,55 BroadTree_B@2,8,133 BroadTree_A@13,9,201 BroadTree_B@-10,-9,77 BroadTree_A@13,-8,20 PicnicTable@1,-2,-10 FlowerTub@4,-2 Bush_A@-16,1*.8 FlowerBush_Yellow@8,1*.9 FlowerBush_Yellow@9.6,0*.8")
scene("harbor", "sea garden south", 237, -1083, 0,
      "BroadTree_A@-14,9,150 BroadTree_B@-2,10,35 BroadTree_A@11,8,72 BroadTree_B@13,-6,300 Bench@-1,-9,180 Bench@3,-9,180 FlowerTub@1,-8.8 Bush_A@-15,-3*.8 Bush_B@-13,-6*.7 FlowerBush_Blue@6,1*.9 Rock_B@-6,1,40*.35")
scene("harbor", "sea garden corner", 278, -1083, 0,
      "BroadTree_B@-13,10,66 BroadTree_A@0,10,12 BroadTree_B@13,8,111 BroadTree_A@-12,-7,250 StoneLantern@2,0 Bush_A@4.4,.8*.7 Bush_B@-.6,1.4*.7 FlowerBush_White@3,-2.4*.8 FlowerBush_Red@1,-2.4*.8 Rock_B@12,-6,15*.4")
scene("gym", "north lawn trees", 660, -632, 0,
      "BroadTree_A@-16,-1 BroadTree_B@-6,1,40 BroadTree_A@6,7,95 BroadTree_B@18,5,160 BroadTree_A@28,6,20 Bush_A@-2,3*.8 Bush_B@11,4*.8 FlowerBush_White@23,3*.9")
scene("gym", "west lawn trees", 616, -692, 90,
      "BroadTree_B@-22,3,15 BroadTree_A@-11,6,75 BroadTree_B@0,8,140 BroadTree_A@11,6,205 BroadTree_B@22,5,60 Bush_A@-16,1*.8 Bush_B@5,3*.7 FlowerBush_Red@8,2*.9 FlowerBush_Yellow@-6,2*.9")
scene("gym", "forecourt hedge north", 640, -732, 65, "Bush_A@4,0*.65 Bush_B@7,0*.65 Bush_A@10,0,90*.65 Bush_B@13,0,40*.65 BroadTree_A@13,6,33 BroadTree_B@22,4,120 FlowerBush_White@16,-.4*.8")
scene("gym", "south lawn trees", 660, -790, 0,
      "BroadTree_A@-20,14,10 BroadTree_B@-10,3,50 BroadTree_A@2,-3,110 BroadTree_B@14,-5,170 Bush_A@-15,6*.8 Bush_B@-3,3*.8 FlowerBush_Yellow@8,-1*.9 FlowerBush_Red@10,-.4*.8")
scene("gym", "east lawn trees", 762, -706, -90,
      "BroadTree_B@-24,3,25 BroadTree_A@-12,5,85 BroadTree_B@14,6,145 Bush_A@-18,2*.8 Bush_B@-6,3*.7 FlowerBush_White@8,2*.9 FlowerBush_Blue@10,1.4*.8 Rock_B@19,2*.4")

# ------------------------------------------------------------------ what the notice boards say: scene -> (title, text)
BOARDS = {
    "ferry line": ("Ferry", "Stand behind the barriers until the ramp is down.  |  One suitcase each. A deck is not a suitcase.  |  "
                           "In fog the boat waits. So will you."),
    "tournament entry": ("Open Tournament", "Write your name, your dorm and one excuse.  |  Forty cards, no more promises than that.  |  "
                                            "The draw is posted at noon and argued about until two."),
    "lawn seminar": ("Seminar on the Lawn", "This week: counting cards you have not seen.  |  Next week: losing on purpose, and why not to.  |  "
                                            "Rain moves us to the reading room."),
    "quay entrance board": ("Harbour Notices", "Ferry: when the horn sounds twice, not once.  |  Lost: one deck box, blue. Reward: one sandwich.  |  "
                                               "Fish market every morning. Do not feed the gulls your losing hand."),
    "reading corner": ("Plaza Board", "Study group, Trap Timing, steps of the academy, sunset.  |  Wanted: fourth player for the card table.  |  "
                                      "The fountain is not a wishing well. Please stop throwing tokens."),
    "club recruitment": ("Club Recruitment", "Photography Club: we capture monsters, on film.  |  Ball Club: every dorm welcome.  |  "
                                             "Cooking Club: ask about the golden egg bread. We will not answer."),
    "yard notice": ("Slifer Yard", "Washing rota: Monday east line, Thursday west line.  |  Bring wood if you want a song.  |  "
                                   "Whoever borrowed the good pan, the fish miss it."),
    "notice corner": ("Ra Yellow Notices", "Telescope booked until Friday.  |  Garden results: row two is ahead by eleven centimetres.  |  "
                                           "Chess lawn open. Draws are recorded."),
    "road-side board": ("Gym Timetable", "Morning: footwork.  |  Noon: draw practice, bring your own deck.  |  Evening: open court.  |  "
                                         "Dummies are to be thanked after use."),
    "school notice": ("Duel Academy", "Up the hill to the plaza, down to the harbour.  |  New students: register at reception first.  |  "
                                      "Keep right, bicycles and hand carts have priority."),
    "referee's table": ("Field Day", "Heats: hurdles, barrels, crate carry.  |  Decks stay in your pocket. Yes, yours too.  |  "
                                     "Record round the hall: 41 seconds, held by a cook."),
    "trail head": ("East Trail", "Forest and hot springs straight on.  |  The old dorm is closed. The path past it is not.  |  "
                                 "Carry a lamp after sunset."),
    "village sign": ("Willow Pond Lane", "Slow, ducks.  |  Vegetables on the table further down. Pay what is fair.  |  "
                                         "Anglers: the pond is deeper than it looks."),
}

# emitters of their own: (kind, x, y, metres above the ground, scale, rate). Fireflies come out by night only.
AIR = [
    ("fireflies", -170, 915, 0.8, 1.6, 1.0),
    ("fireflies", 1096, 298, 0.8, 1.6, 1.0),
    ("fireflies", 722, 338, 0.8, 1.6, 1.0),
    ("fireflies", 975, -20, 0.8, 1.6, 1.0),
    ("fireflies", 212, -528, 0.8, 1.6, 1.0),
    ("fireflies", -30, 880, 0.8, 1.6, 1.0),
    ("fireflies", 756, 110, 0.8, 1.4, 0.8),
    ("steam", 936, 520, 0.1, 0.8, 0.7),
    ("steam", 1034, 338, 0.1, 0.5, 0.6),
]

# (area, kind, x, y, metres above the ground, radius, height of the band, birds), metres
FLOCKS = [
    ("slifer", "songbird", -1040, -270, 12, 70, 18, 8),
    ("ra", "songbird", -680, -640, 12, 75, 18, 8),
    ("obelisk_boys", "songbird", -560, 470, 14, 45, 18, 8),       # over their forecourts: round the middle of a
    ("obelisk_girls", "songbird", -170, 880, 14, 45, 18, 8),      # dorm they flew through its walls and towers
    ("hotsprings", "songbird", 1075, 325, 12, 60, 18, 8),
    ("millbrook", "songbird", 375, 15, 12, 65, 18, 8),
    ("willow_pond", "songbird", 150, -545, 12, 70, 18, 8),
    ("waterfall", "songbird", 335, 905, 10, 40, 18, 8),
    ("cliffs", "gull", -1100, 150, 25, 80, 22, 8),
    ("obelisk_girls", "butterfly", -190, 896, 0.6, 12, 1.5, 8),
    ("obelisk_boys", "butterfly", -562, 488, 0.6, 12, 1.5, 8),
    ("willow_pond", "butterfly", 196, -548, 0.6, 9, 1.5, 8),
    ("ra", "butterfly", -731, -621, 0.6, 8, 1.5, 6),
]
