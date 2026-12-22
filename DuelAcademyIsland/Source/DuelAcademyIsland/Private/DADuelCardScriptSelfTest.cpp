// Duel Academy Island - one question per scripted card.
//
// Every block builds a small board, does one thing and checks what the card text
// promises.  Run with the other duel system checks (DADuelSystemsSelfTest::Run).

#include "DADuelTestBoard.h"

namespace DADuelSystemsSelfTest
{
	static void TestCardScripts1(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_000"));
			B.Put(EDuelOwner::Player, TEXT("Mechanicalchaser"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Limiter Removal")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Limiter Removal"));
			Check(B.Atk(B.Me(), TEXT("Mechanicalchaser")) == 3700 && B.Atk(B.Me(), TEXT("Gemini Elf")) == 1900, TEXT("Limiter Removal doubles Machines"));
		}
		{
			FBoard B(Db, TEXT("CARD_001"));
			B.Put(EDuelOwner::Player, TEXT("Mechanicalchaser"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Limiter Removal")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Limiter Removal"));
			B.Duel.EndTurn();
			Check(!B.Has(B.Me().Monsters, TEXT("Mechanicalchaser")) && B.Has(B.Me().Monsters, TEXT("Gemini Elf")), TEXT("Limiter Removal destroys the Machines in the End Phase"));
		}
		{
			FBoard B(Db, TEXT("CARD_002"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Player, TEXT("Ring of Destruction"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ring of Destruction"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Me().LP == 5000 && B.Foe().LP == 5000, TEXT("Ring of Destruction burns both duelists"));
		}
		{
			FBoard B(Db, TEXT("CARD_003"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Player, TEXT("Ring of Destruction"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerLp = 3000;
			B.Setup.OpponentLp = 3000;
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ring of Destruction"));
			Check(B.Duel.IsOver() && B.Duel.IsDraw(), TEXT("Ring of Destruction can end the duel in a draw"));
		}
		{
			FBoard B(Db, TEXT("CARD_004"));
			B.Put(EDuelOwner::Player, TEXT("Guardian Angel Joan"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Guardian Angel Joan"), TEXT("Gemini Elf"));
			Check(B.Me().LP == 9900, TEXT("Guardian Angel Joan heals by the destroyed monster's ATK"));
		}
		{
			FBoard B(Db, TEXT("CARD_005"));
			B.Put(EDuelOwner::Player, TEXT("Absorbing Kid from the Sky"));
			B.Put(EDuelOwner::Opponent, TEXT("Silver Fang"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Absorbing Kid from the Sky"), TEXT("Silver Fang"));
			Check(B.Me().LP == 8900, TEXT("Absorbing Kid from the Sky heals 300 per Level"));
		}
		{
			FBoard B(Db, TEXT("CARD_006"));
			B.Put(EDuelOwner::Player, TEXT("Ancient Gear Golem"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Ancient Gear Golem"), TEXT("Mystical Elf"));
			Check(B.Foe().LP == 7000 && B.Has(B.Me().Monsters, TEXT("Ancient Gear Golem")) && B.Has(B.Foe().Spells, TEXT("Mirror Force")), TEXT("Ancient Gear Golem deals piercing damage and silences Traps"));
		}
		{
			FBoard B(Db, TEXT("CARD_007"));
			B.Put(EDuelOwner::Player, TEXT("Ancient Gear Beast"));
			B.Put(EDuelOwner::Opponent, TEXT("Giant Rat"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Ancient Gear Beast"), TEXT("Giant Rat"));
			Check(FBoard::Count(B.Foe().Monsters) == 0 && B.Foe().LP == 7400, TEXT("Ancient Gear Beast negates the effects of its victims"));
		}
		{
			FBoard B(Db, TEXT("CARD_008"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, true, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Swords of Revealing Light")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Swords of Revealing Light"));
			Check(B.Foe().Monsters.ContainsByPredicate([](const FDuelCard& C) { return C.IsValid() && C.bFaceUp; }), TEXT("Swords of Revealing Light turns hidden monsters face-up"));
		}
		{
			FBoard B(Db, TEXT("CARD_009"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Swords of Revealing Light")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Swords of Revealing Light"));
			B.PassTurn();
			B.PassTurn();
			const bool bStays = B.Has(B.Me().Spells, TEXT("Swords of Revealing Light"));
			B.PassTurn();
			Check(bStays && B.Me().LP == 8000 && !B.Has(B.Me().Spells, TEXT("Swords of Revealing Light")), TEXT("Swords of Revealing Light stops three attacks"));
		}
		{
			FBoard B(Db, TEXT("CARD_010"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Marie the Fallen One")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Me().LP == 8400, TEXT("Marie the Fallen One heals from the Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_011"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Beast Serket"));
			B.Start();
			B.Settle();
			B.Duel.EnterBattlePhase();
			Check(!B.Has(B.Me().Monsters, TEXT("Mystical Beast Serket")), TEXT("Mystical Beast Serket needs Cathedral of Nobles"));
		}
		{
			FBoard B(Db, TEXT("CARD_012"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Beast Serket"));
			B.Put(EDuelOwner::Player, TEXT("Cathedral of Nobles"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Mystical Beast Serket"), TEXT("Gemini Elf"));
			Check(B.Atk(B.Me(), TEXT("Mystical Beast Serket")) == 3000 && B.Has(B.Foe().Banished, TEXT("Gemini Elf")), TEXT("Mystical Beast Serket grows and banishes its victims"));
		}
		{
			FBoard B(Db, TEXT("CARD_013"));
			B.Put(EDuelOwner::Player, TEXT("Panther Warrior"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Panther Warrior"));
			Check(B.Foe().LP == 6000 && B.Has(B.Me().Graveyard, TEXT("Mystical Elf")), TEXT("Panther Warrior tributes a monster to attack"));
		}
		{
			FBoard B(Db, TEXT("CARD_014"));
			B.Put(EDuelOwner::Player, TEXT("Panther Warrior"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Panther Warrior"));
			Check(B.Foe().LP == 8000, TEXT("Panther Warrior cannot attack alone"));
		}
		{
			FBoard B(Db, TEXT("CARD_015"));
			B.Put(EDuelOwner::Player, TEXT("Dark Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Dark Elf"));
			Check(B.Me().LP == 7000 && B.Foe().LP == 6000, TEXT("Dark Elf pays 1000 Life Points to attack"));
		}
		{
			FBoard B(Db, TEXT("CARD_017"));
			B.Put(EDuelOwner::Player, TEXT("Shinato, King of a Higher Plane"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Shinato, King of a Higher Plane"), TEXT("Gemini Elf"));
			Check(B.Foe().LP == 6100, TEXT("Shinato, King of a Higher Plane burns for the ATK of a defender"));
		}
		{
			FBoard B(Db, TEXT("CARD_018"));
			B.Put(EDuelOwner::Player, TEXT("Mefist the Infernal General"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"), EDuelZone::Monster, false, true);
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Mefist the Infernal General"), TEXT("Gemini Elf"));
			Check(B.Foe().LP == 7100 && B.Foe().Hand.Num() == 0, TEXT("Mefist the Infernal General pierces and strips the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_019"));
			B.Put(EDuelOwner::Player, TEXT("White Magician Pikeru"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Me().LP == 9600, TEXT("White Magician Pikeru heals per monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_020"));
			B.Put(EDuelOwner::Player, TEXT("Ebon Magician Curran"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Giant Soldier of Stone"), EDuelZone::Monster, false, true);
			B.Setup.OpponentDeck = { B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Foe().LP <= 7700, TEXT("Ebon Magician Curran burns per monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_021"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Reflect Bounder"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Reflect Bounder"));
			Check(B.Me().LP == 5000, TEXT("Reflect Bounder burns its attacker's controller"));
		}
		{
			FBoard B(Db, TEXT("CARD_022"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Player, TEXT("Robbin' Goblin"), EDuelZone::SpellTrap);
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Foe().Hand.Num() == 1, TEXT("Robbin' Goblin takes a card with every hit"));
		}
		{
			FBoard B(Db, TEXT("CARD_023"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Player, TEXT("Robbin' Zombie"), EDuelZone::SpellTrap);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Foe().Graveyard.Num() == 1, TEXT("Robbin' Zombie mills with every hit"));
		}
		{
			FBoard B(Db, TEXT("CARD_024"));
			B.Put(EDuelOwner::Player, TEXT("Fire Princess"));
			B.Setup.PlayerHand = { B.Card(TEXT("Dian Keto the Cure Master")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Dian Keto the Cure Master"));
			Check(B.Foe().LP == 7500, TEXT("Fire Princess burns whenever her controller gains Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_025"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Obnoxious Celtic Guard"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Obnoxious Celtic Guard"));
			Check(B.Has(B.Foe().Monsters, TEXT("Obnoxious Celtic Guard")) && B.Foe().LP == 6400, TEXT("Obnoxious Celtic Guard survives strong attackers"));
		}
	}

	static void TestCardScripts2(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_026"));
			B.Put(EDuelOwner::Player, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Put(EDuelOwner::Opponent, TEXT("Obnoxious Celtic Guard"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("La Jinn the Mystical Genie of the Lamp"), TEXT("Obnoxious Celtic Guard"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Obnoxious Celtic Guard")), TEXT("Obnoxious Celtic Guard falls to weak attackers"));
		}
		{
			FBoard B(Db, TEXT("CARD_027"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("La Jinn the Mystical Genie of the Lamp"), EDuelZone::Monster, false, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Big Bang Shot")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Big Bang Shot"));
			B.Hit(TEXT("Gemini Elf"), TEXT("La Jinn the Mystical Genie of the Lamp"));
			Check(B.Atk(B.Me(), TEXT("Gemini Elf")) == 2300 && B.Foe().LP == 6700, TEXT("Big Bang Shot gives its bearer piercing damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_028"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Kelbek"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Kelbek"));
			Check(B.Has(B.Me().Hand, TEXT("Blue-Eyes White Dragon")), TEXT("Kelbek returns its attacker to the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_029"));
			B.Put(EDuelOwner::Player, TEXT("Yamata Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Yamata Dragon"));
			Check(B.Me().Hand.Num() == 5, TEXT("Yamata Dragon refills the hand to five"));
		}
		{
			FBoard B(Db, TEXT("CARD_030"));
			B.Put(EDuelOwner::Player, TEXT("Hino-Kagu-Tsuchi"));
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Hino-Kagu-Tsuchi"));
			B.PassTurn();
			Check(B.Has(B.Foe().Graveyard, TEXT("Mystical Elf")), TEXT("Hino-Kagu-Tsuchi strips the hand before the next draw"));
		}
		{
			FBoard B(Db, TEXT("CARD_031"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Lava Golem")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Lava Golem")), Error);
			B.Settle();
			Check(bDone && FBoard::Count(B.Foe().Monsters) == 1 && B.Has(B.Foe().Monsters, TEXT("Lava Golem")), TEXT("Lava Golem replaces two of the opponent's monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_032"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Lava Golem")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Lava Golem")), Error);
			B.Settle();
			B.PassTurn();
			Check(B.Foe().LP == 7000, TEXT("Lava Golem burns the duelist it was given to"));
		}
		{
			FBoard B(Db, TEXT("CARD_033"));
			B.Put(EDuelOwner::Player, TEXT("Ojama Trio"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ojama Trio"));
			Check(FBoard::Count(B.Foe().Monsters) == 3, TEXT("Ojama Trio fills the opponent's field"));
		}
		{
			FBoard B(Db, TEXT("CARD_034"));
			B.Put(EDuelOwner::Player, TEXT("Ojama Trio"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ojama Trio"));
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Ojama Token"));
			Check(FBoard::Count(B.Foe().Monsters) == 2 && B.Foe().LP == 7700 && B.Foe().Graveyard.Num() == 0, TEXT("an Ojama Token costs its controller 300 when destroyed"));
		}
		{
			FBoard B(Db, TEXT("CARD_035"));
			B.Setup.PlayerHand = { B.Card(TEXT("Scapegoat")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Scapegoat"));
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Gemini Elf")), {}, false, Error);
			B.Settle();
			Check(FBoard::Count(B.Me().Monsters) == 4 && B.Has(B.Me().Hand, TEXT("Gemini Elf")), TEXT("Scapegoat summons four tokens and locks other summons"));
		}
		{
			FBoard B(Db, TEXT("CARD_036"));
			B.Setup.PlayerHand = { B.Card(TEXT("Stray Lambs")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Stray Lambs"));
			Check(FBoard::Count(B.Me().Monsters) == 2, TEXT("Stray Lambs summons two tokens"));
		}
		{
			FBoard B(Db, TEXT("CARD_038"));
			B.Put(EDuelOwner::Player, TEXT("Getsu Fuhma"));
			B.Put(EDuelOwner::Opponent, TEXT("Summoned Skull"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Getsu Fuhma"), TEXT("Summoned Skull"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Summoned Skull")), TEXT("Getsu Fuhma destroys Fiends after the battle"));
		}
		{
			FBoard B(Db, TEXT("CARD_039"));
			B.Put(EDuelOwner::Player, TEXT("Silver Fang"));
			B.Put(EDuelOwner::Opponent, TEXT("Two Thousand Needles"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Silver Fang"), TEXT("Two Thousand Needles"));
			Check(!B.Has(B.Me().Monsters, TEXT("Silver Fang")), TEXT("Two Thousand Needles destroys attackers weaker than its DEF"));
		}
		{
			FBoard B(Db, TEXT("CARD_040"));
			B.Put(EDuelOwner::Player, TEXT("Battle Footballer"));
			B.Put(EDuelOwner::Opponent, TEXT("Des Kangaroo"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Battle Footballer"), TEXT("Des Kangaroo"));
			Check(!B.Has(B.Me().Monsters, TEXT("Battle Footballer")), TEXT("Des Kangaroo destroys attackers weaker than its DEF"));
		}
		{
			FBoard B(Db, TEXT("CARD_041"));
			B.Put(EDuelOwner::Player, TEXT("Warrior of Zera"));
			B.Put(EDuelOwner::Player, TEXT("The Sanctuary in the Sky"), EDuelZone::Field);
			B.Setup.PlayerHand = { B.Card(TEXT("Archlord Zerato")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Archlord Zerato")), Error);
			B.Settle();
			Check(bDone && B.Has(B.Me().Monsters, TEXT("Archlord Zerato")) && B.Has(B.Me().Graveyard, TEXT("Warrior of Zera")), TEXT("Archlord Zerato is summoned from Warrior of Zera"));
		}
		{
			FBoard B(Db, TEXT("CARD_042"));
			B.Put(EDuelOwner::Player, TEXT("Archlord Zerato"));
			B.Put(EDuelOwner::Player, TEXT("The Sanctuary in the Sky"), EDuelZone::Field);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Archlord Zerato")), Error);
			B.Settle();
			Check(FBoard::Count(B.Foe().Monsters) == 0 && B.Me().Hand.Num() == 0, TEXT("Archlord Zerato discards a LIGHT monster to clear the field"));
		}
		{
			FBoard B(Db, TEXT("CARD_043"));
			B.Put(EDuelOwner::Player, TEXT("Dunames Dark Witch"));
			B.Put(EDuelOwner::Player, TEXT("The Sanctuary in the Sky"), EDuelZone::Field);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Dunames Dark Witch"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Me().LP == 8000, TEXT("The Sanctuary in the Sky protects Fairies from battle damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_044"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Player, TEXT("Hoshiningen"));
			B.Put(EDuelOwner::Player, TEXT("Solar Ray"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Solar Ray"));
			Check(B.Foe().LP == 6800, TEXT("Solar Ray burns per LIGHT monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_045"));
			B.Put(EDuelOwner::Player, TEXT("Pyramid of Light"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Andro Sphinx")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Andro Sphinx")), Error);
			B.Settle();
			B.Hit(TEXT("Andro Sphinx"));
			Check(bDone && B.Me().LP == 7500 && B.Foe().LP == 8000, TEXT("Andro Sphinx costs 500 and cannot attack at once"));
		}
		{
			FBoard B(Db, TEXT("CARD_046"));
			B.Put(EDuelOwner::Player, TEXT("Penumbral Soldier Lady"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Penumbral Soldier Lady"), TEXT("Blue-Eyes White Dragon"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Atk(B.Me(), TEXT("Penumbral Soldier Lady")) == 2100, TEXT("Penumbral Soldier Lady overpowers LIGHT monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_047"));
			B.Put(EDuelOwner::Player, TEXT("Big Core"));
			B.Put(EDuelOwner::Opponent, TEXT("Kuriboh"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Big Core"), TEXT("Kuriboh"));
			Check(!B.Has(B.Me().Monsters, TEXT("Big Core")), TEXT("Big Core spends a counter and breaks without one"));
		}
		{
			FBoard B(Db, TEXT("CARD_048"));
			B.Put(EDuelOwner::Player, TEXT("Poison Fangs"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Silver Fang"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Silver Fang"));
			Check(B.Foe().LP == 8000 - 1200 - 500, TEXT("Poison Fangs burns when a Beast deals damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_049"));
			B.Put(EDuelOwner::Player, TEXT("Poison Fangs"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Foe().LP == 6100, TEXT("Poison Fangs ignores other monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_050"));
			B.Put(EDuelOwner::Player, TEXT("Drillroid"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Drillroid"), TEXT("Blue-Eyes White Dragon"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Me().LP == 8000, TEXT("Drillroid destroys defenders before damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_051"));
			B.Put(EDuelOwner::Player, TEXT("Swamp Battleguard"));
			B.Put(EDuelOwner::Player, TEXT("Lava Battleguard"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Swamp Battleguard")) == 2300 && B.Atk(B.Me(), TEXT("Lava Battleguard")) == 2050, TEXT("the Battleguards strengthen each other"));
		}
	}

	static void TestCardScripts3(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_052"));
			B.Put(EDuelOwner::Player, TEXT("White Magical Hat"));
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("White Magical Hat"));
			Check(B.Foe().Hand.Num() == 0, TEXT("White Magical Hat takes a card"));
		}
		{
			FBoard B(Db, TEXT("CARD_053"));
			B.Put(EDuelOwner::Player, TEXT("Dimensional Warrior"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Dimensional Warrior"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Has(B.Foe().Banished, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Banished, TEXT("Dimensional Warrior")), TEXT("Dimensional Warrior banishes both fighters"));
		}
		{
			FBoard B(Db, TEXT("CARD_054"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Widespread Ruin"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(!B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Monsters, TEXT("Gemini Elf")), TEXT("Widespread Ruin takes the strongest attacker"));
		}
		{
			FBoard B(Db, TEXT("CARD_056"));
			B.Put(EDuelOwner::Player, TEXT("Toon Summoned Skull"));
			B.Put(EDuelOwner::Player, TEXT("Toon World"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Toon Summoned Skull"));
			Check(B.Foe().LP == 5500 && B.Me().LP == 7500, TEXT("Toon Summoned Skull attacks directly for 500 Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_057"));
			B.Put(EDuelOwner::Player, TEXT("Toon Dark Magician Girl"));
			B.Put(EDuelOwner::Player, TEXT("Toon World"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Dark Magician")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Toon Dark Magician Girl"));
			Check(B.Foe().LP == 5700 && B.Me().LP == 8000, TEXT("Toon Dark Magician Girl attacks directly for free"));
		}
		{
			FBoard B(Db, TEXT("CARD_058"));
			B.Put(EDuelOwner::Player, TEXT("Toon Gemini Elf"));
			B.Put(EDuelOwner::Player, TEXT("Toon World"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Space Typhoon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Mystical Space Typhoon"));
			Check(!B.Has(B.Me().Monsters, TEXT("Toon Gemini Elf")), TEXT("Toons disappear with Toon World"));
		}
		{
			FBoard B(Db, TEXT("CARD_059"));
			B.Setup.PlayerHand = { B.Card(TEXT("Toon World")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Toon World"));
			Check(B.Me().LP == 7000 && B.Has(B.Me().Spells, TEXT("Toon World")), TEXT("Toon World costs 1000 Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_060"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("The Fiend Megacyber")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("The Fiend Megacyber")), Error);
			B.Settle();
			Check(bDone && B.Has(B.Me().Monsters, TEXT("The Fiend Megacyber")), TEXT("The Fiend Megacyber arrives when outnumbered by two"));
		}
		{
			FBoard B(Db, TEXT("CARD_061"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("The Fiend Megacyber")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("The Fiend Megacyber")), Error);
			B.Settle();
			Check(!bDone, TEXT("The Fiend Megacyber stays in the hand otherwise"));
		}
		{
			FBoard B(Db, TEXT("CARD_062"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Copycat")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Copycat")), {}, false, Error);
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Copycat")) == 3000, TEXT("Copycat copies the original ATK"));
		}
		{
			FBoard B(Db, TEXT("CARD_063"));
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Magic Curtain")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Dark Magician")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Dark Magic Curtain"));
			Check(B.Me().LP == 4000 && B.Has(B.Me().Monsters, TEXT("Dark Magician")), TEXT("Dark Magic Curtain halves the Life Points for Dark Magician"));
		}
		{
			FBoard B(Db, TEXT("CARD_064"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("The Unhappy Maiden"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("The Unhappy Maiden"));
			Check(B.Duel.GetPhase() != EDuelPhase::Battle, TEXT("The Unhappy Maiden ends the Battle Phase"));
		}
		{
			FBoard B(Db, TEXT("CARD_065"));
			B.Put(EDuelOwner::Player, TEXT("Gearfried the Iron Knight"));
			B.Setup.PlayerHand = { B.Card(TEXT("Black Pendant")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Black Pendant"));
			Check(B.Atk(B.Me(), TEXT("Gearfried the Iron Knight")) == 1800 && !B.Has(B.Me().Spells, TEXT("Black Pendant")), TEXT("Gearfried the Iron Knight sheds Equip Cards"));
		}
		{
			FBoard B(Db, TEXT("CARD_066"));
			B.Put(EDuelOwner::Player, TEXT("Solemn Wishes"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Pot of Greed")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Pot of Greed"));
			Check(B.Me().LP == 8500, TEXT("Solemn Wishes heals once per draw"));
		}
		{
			FBoard B(Db, TEXT("CARD_067"));
			B.Put(EDuelOwner::Player, TEXT("The Unfriendly Amazon"));
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(!B.Has(B.Me().Monsters, TEXT("The Unfriendly Amazon")), TEXT("The Unfriendly Amazon leaves without a companion"));
		}
		{
			FBoard B(Db, TEXT("CARD_068"));
			B.Setup.PlayerHand = { B.Card(TEXT("Marauding Captain")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Marauding Captain")), {}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Gemini Elf")), TEXT("Marauding Captain brings a comrade"));
		}
		{
			FBoard B(Db, TEXT("CARD_069"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Marauding Captain"));
			B.Put(EDuelOwner::Opponent, TEXT("Masaki the Legendary Swordsman"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Masaki the Legendary Swordsman"));
			Check(B.Has(B.Foe().Monsters, TEXT("Masaki the Legendary Swordsman")), TEXT("Marauding Captain shields other Warriors"));
		}
		{
			FBoard B(Db, TEXT("CARD_070"));
			B.Put(EDuelOwner::Player, TEXT("Reckless Greed"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Reckless Greed"));
			const int32 Drawn = B.Me().Hand.Num();
			B.PassTurn();
			B.PassTurn();
			const int32 Skipped = B.Me().Hand.Num();
			B.PassTurn();
			Check(Drawn == 2 && Skipped == 2 && B.Me().Hand.Num() == 3, TEXT("Reckless Greed trades two draws for two cards"));
		}
		{
			FBoard B(Db, TEXT("CARD_071"));
			B.Put(EDuelOwner::Player, TEXT("Coffin Seller"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Gemini Elf"));
			Check(B.Foe().LP == 7700, TEXT("Coffin Seller burns for monsters sent to the Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_072"));
			B.Put(EDuelOwner::Player, TEXT("Magical Marionette"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Pot of Greed")), B.Card(TEXT("Dian Keto the Cure Master")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Pot of Greed"));
			B.Cast(TEXT("Dian Keto the Cure Master"));
			Check(B.Atk(B.Me(), TEXT("Magical Marionette")) == 2400, TEXT("Magical Marionette collects Spell Counters"));
		}
		{
			FBoard B(Db, TEXT("CARD_073"));
			B.Put(EDuelOwner::Player, TEXT("Magical Marionette"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Pot of Greed")), B.Card(TEXT("Dian Keto the Cure Master")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Pot of Greed"));
			B.Cast(TEXT("Dian Keto the Cure Master"));
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Magical Marionette")), Error);
			B.Settle();
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Atk(B.Me(), TEXT("Magical Marionette")) == 2000, TEXT("Magical Marionette spends two counters to destroy a monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_074"));
			B.Setup.PlayerHand = { B.Card(TEXT("Contract with Exodia")), B.Card(TEXT("Exodia Necross")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Exodia the Forbidden One")), B.Card(TEXT("Right Arm of the Forbidden One")), B.Card(TEXT("Right Leg of the Forbidden One")), B.Card(TEXT("Left Arm of the Forbidden One")), B.Card(TEXT("Left Leg of the Forbidden One")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Contract with Exodia"));
			Check(B.Has(B.Me().Monsters, TEXT("Exodia Necross")), TEXT("Contract with Exodia summons Exodia Necross"));
		}
		{
			FBoard B(Db, TEXT("CARD_075"));
			B.Put(EDuelOwner::Player, TEXT("Exodia Necross"), EDuelZone::Monster, false, true);
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Exodia the Forbidden One")), B.Card(TEXT("Right Arm of the Forbidden One")), B.Card(TEXT("Right Leg of the Forbidden One")), B.Card(TEXT("Left Arm of the Forbidden One")), B.Card(TEXT("Left Leg of the Forbidden One")) };
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Dark Hole"));
			B.PassTurn();
			Check(B.Atk(B.Me(), TEXT("Exodia Necross")) == 2800, TEXT("Exodia Necross cannot be destroyed and grows"));
		}
		{
			FBoard B(Db, TEXT("CARD_076"));
			B.Put(EDuelOwner::Player, TEXT("Exodia Necross"));
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Exodia the Forbidden One")) };
			B.Start();
			B.Settle();
			B.Duel.EnterBattlePhase();
			Check(!B.Has(B.Me().Monsters, TEXT("Exodia Necross")), TEXT("Exodia Necross falls without the five pieces"));
		}
		{
			FBoard B(Db, TEXT("CARD_077"));
			B.Put(EDuelOwner::Player, TEXT("Gyaku-Gire Panda"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Gyaku-Gire Panda")) == 1800, TEXT("Gyaku-Gire Panda grows with the opponent's field"));
		}
	}

	static void TestCardScripts4(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_078"));
			B.Put(EDuelOwner::Player, TEXT("Dark Magician"));
			B.Setup.PlayerHand = { B.Card(TEXT("Knight's Title")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Dark Magician Knight")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Knight's Title"));
			Check(B.Has(B.Me().Monsters, TEXT("Dark Magician Knight")) && B.Has(B.Me().Graveyard, TEXT("Dark Magician")), TEXT("Knight's Title promotes Dark Magician"));
		}
		{
			FBoard B(Db, TEXT("CARD_079"));
			B.Put(EDuelOwner::Player, TEXT("Sasuke Samurai #3"));
			B.Setup.OpponentDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Sasuke Samurai #3"));
			Check(B.Foe().Hand.Num() == 7, TEXT("Sasuke Samurai #3 fills the opponent's hand to seven"));
		}
		{
			FBoard B(Db, TEXT("CARD_080"));
			B.Put(EDuelOwner::Player, TEXT("Theban Nightmare"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Theban Nightmare")) == 3000, TEXT("Theban Nightmare is strongest alone"));
		}
		{
			FBoard B(Db, TEXT("CARD_081"));
			B.Put(EDuelOwner::Opponent, TEXT("Protector of the Sanctuary"));
			B.Setup.PlayerHand = { B.Card(TEXT("Pot of Greed")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Pot of Greed"));
			Check(B.Me().Hand.Num() == 0, TEXT("Protector of the Sanctuary stops extra draws"));
		}
		{
			FBoard B(Db, TEXT("CARD_082"));
			B.Put(EDuelOwner::Player, TEXT("Enraged Muka Muka"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Enraged Muka Muka")) == 2000, TEXT("Enraged Muka Muka grows with the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_083"));
			B.Put(EDuelOwner::Player, TEXT("Harpie Lady 1"));
			B.Put(EDuelOwner::Opponent, TEXT("Harpie's Brother"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Harpie Lady 1")) == 1600 && B.Atk(B.Foe(), TEXT("Harpie's Brother")) == 2100, TEXT("Harpie Lady 1 lifts every WIND monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_084"));
			B.Put(EDuelOwner::Player, TEXT("Harpie Lady 3"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Harpie Lady 3"), TEXT("Blue-Eyes White Dragon"));
			const int32 Lp = B.Me().LP;
			B.PassTurn();
			Check(B.Me().LP == Lp, TEXT("Harpie Lady 3 grounds the monster it fought"));
		}
		{
			FBoard B(Db, TEXT("CARD_085"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Thestalos the Firestorm Monarch")) };
			B.Setup.OpponentHand = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Thestalos the Firestorm Monarch")), {B.Find(B.Me().Monsters, TEXT("Mystical Elf"))}, false, Error);
			B.Settle();
			Check(B.Foe().Hand.Num() == 0 && B.Foe().LP == 7200, TEXT("Thestalos burns for the Level of the discarded monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_086"));
			B.Put(EDuelOwner::Opponent, TEXT("Torrential Tribute"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Eagle Eye")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Eagle Eye")), {}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Eagle Eye")), TEXT("Eagle Eye's summon cannot be answered"));
		}
		{
			FBoard B(Db, TEXT("CARD_087"));
			B.Put(EDuelOwner::Player, TEXT("Pitch-Black Warwolf"));
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Pitch-Black Warwolf"));
			Check(B.Foe().LP == 6400, TEXT("Pitch-Black Warwolf silences Traps in the Battle Phase"));
		}
		{
			FBoard B(Db, TEXT("CARD_088"));
			B.Put(EDuelOwner::Player, TEXT("Kangaroo Champ"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Kangaroo Champ"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Foe().Monsters.ContainsByPredicate([](const FDuelCard& C) { return C.IsValid() && C.Position == EDuelPosition::Defense; }), TEXT("Kangaroo Champ kicks its opponent into Defense Position"));
		}
		{
			FBoard B(Db, TEXT("CARD_089"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Mecha-Dog Marron"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Mecha-Dog Marron"));
			Check(B.Me().LP == 7000 && B.Foe().LP == 8000 - 2000 - 1000, TEXT("Mecha-Dog Marron burns both sides when it loses a battle"));
		}
		{
			FBoard B(Db, TEXT("CARD_090"));
			B.Put(EDuelOwner::Player, TEXT("Mecha-Dog Marron"));
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Dark Hole"));
			Check(B.Me().LP == 8000 && B.Foe().LP == 7000, TEXT("Mecha-Dog Marron burns the opponent when an effect destroys it"));
		}
		{
			FBoard B(Db, TEXT("CARD_091"));
			B.Put(EDuelOwner::Player, TEXT("Shadowslayer"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Shadowslayer"));
			Check(B.Foe().LP == 6600, TEXT("Shadowslayer slips past defenders"));
		}
		{
			FBoard B(Db, TEXT("CARD_092"));
			B.Put(EDuelOwner::Player, TEXT("Red-Eyes B. Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Red-Eyes Darkness Dragon")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Red-Eyes Darkness Dragon")), Error);
			B.Settle();
			Check(bDone && B.Atk(B.Me(), TEXT("Red-Eyes Darkness Dragon")) == 3000, TEXT("Red-Eyes Darkness Dragon grows with Dragons in the Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_093"));
			B.Put(EDuelOwner::Opponent, TEXT("Des Wombat"));
			B.Setup.PlayerHand = { B.Card(TEXT("Hinotama")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Hinotama"));
			Check(B.Foe().LP == 8000, TEXT("Des Wombat blocks effect damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_094"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("King of the Skull Servants"));
			B.Setup.OpponentGraveyard = { B.Card(TEXT("Skull Servant")), B.Card(TEXT("Skull Servant")) };
			B.Start();
			B.Settle();
			const int32 Before = B.Atk(B.Foe(), TEXT("King of the Skull Servants"));
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("King of the Skull Servants"));
			Check(Before == 2000 && B.Has(B.Foe().Monsters, TEXT("King of the Skull Servants")) && B.Has(B.Foe().Banished, TEXT("Skull Servant")), TEXT("King of the Skull Servants counts bones and rises again"));
		}
		{
			FBoard B(Db, TEXT("CARD_095"));
			B.Put(EDuelOwner::Player, TEXT("Giant Kozaky"));
			B.Start();
			B.Settle();
			B.Duel.EnterBattlePhase();
			Check(!B.Has(B.Me().Monsters, TEXT("Giant Kozaky")) && B.Me().LP == 5500, TEXT("Giant Kozaky crushes its controller without Kozaky"));
		}
		{
			FBoard B(Db, TEXT("CARD_096"));
			B.Put(EDuelOwner::Player, TEXT("Beta The Magnet Warrior"));
			B.Put(EDuelOwner::Player, TEXT("Gamma The Magnet Warrior"));
			B.Setup.PlayerHand = { B.Card(TEXT("Valkyrion the Magna Warrior")), B.Card(TEXT("Alpha The Magnet Warrior")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Valkyrion the Magna Warrior")), Error);
			B.Settle();
			Check(bDone && FBoard::Count(B.Me().Monsters) == 1 && B.Me().Graveyard.Num() == 3, TEXT("Valkyrion is built from the three Magna Warriors"));
		}
		{
			FBoard B(Db, TEXT("CARD_097"));
			B.Put(EDuelOwner::Player, TEXT("Valkyrion the Magna Warrior"));
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Alpha The Magnet Warrior")), B.Card(TEXT("Beta The Magnet Warrior")), B.Card(TEXT("Gamma The Magnet Warrior")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Valkyrion the Magna Warrior")), Error);
			B.Settle();
			Check(FBoard::Count(B.Me().Monsters) == 3 && B.Has(B.Me().Graveyard, TEXT("Valkyrion the Magna Warrior")), TEXT("Valkyrion splits into its three parts"));
		}
		{
			FBoard B(Db, TEXT("CARD_098"));
			B.Put(EDuelOwner::Player, TEXT("Ojama Green"));
			B.Put(EDuelOwner::Player, TEXT("Ojama Yellow"));
			B.Put(EDuelOwner::Player, TEXT("Ojama Black"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Ojama Delta Hurricane!!")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ojama Delta Hurricane!!"));
			Check(FBoard::Count(B.Foe().Monsters) == 0 && FBoard::Count(B.Foe().Spells) == 0 && FBoard::Count(B.Me().Monsters) == 3, TEXT("Ojama Delta Hurricane!! wipes the opponent's side"));
		}
		{
			FBoard B(Db, TEXT("CARD_099"));
			B.Put(EDuelOwner::Player, TEXT("Mataza the Zapper"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Mataza the Zapper"));
			B.Hit(TEXT("Mataza the Zapper"));
			Check(B.Foe().LP == 5400, TEXT("Mataza the Zapper attacks twice"));
		}
		{
			FBoard B(Db, TEXT("CARD_100"));
			B.Put(EDuelOwner::Opponent, TEXT("Mechanical Hound"));
			B.Setup.PlayerHand = { B.Card(TEXT("Pot of Greed")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Pot of Greed"));
			Check(B.Has(B.Me().Hand, TEXT("Pot of Greed")), TEXT("Mechanical Hound blocks Spells with an empty hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_101"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Enchanted Javelin"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Foe().LP == 8000, TEXT("Enchanted Javelin heals by the attacker's ATK"));
		}
		{
			FBoard B(Db, TEXT("CARD_102"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Numinous Healer"), EDuelZone::SpellTrap, true);
			B.Setup.OpponentGraveyard = { B.Card(TEXT("Numinous Healer")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Foe().LP == 8000 - 1900 + 1500 || B.Foe().LP == 8000 - 1900 + 2000, TEXT("Numinous Healer answers damage"));
		}
	}

	static void TestCardScripts5(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_103"));
			B.Put(EDuelOwner::Player, TEXT("Dunames Dark Witch"));
			B.Setup.PlayerHand = { B.Card(TEXT("Cestus of Dagla")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Cestus of Dagla"));
			B.Hit(TEXT("Dunames Dark Witch"));
			Check(B.Foe().LP == 5700 && B.Me().LP == 10300, TEXT("Cestus of Dagla drains what its bearer deals"));
		}
		{
			FBoard B(Db, TEXT("CARD_104"));
			B.Put(EDuelOwner::Player, TEXT("Zolga"));
			B.Setup.PlayerHand = { B.Card(TEXT("Summoned Skull")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Summoned Skull")), {B.Find(B.Me().Monsters, TEXT("Zolga"))}, false, Error);
			B.Settle();
			Check(B.Me().LP == 10000, TEXT("Zolga heals its owner when tributed"));
		}
		{
			FBoard B(Db, TEXT("CARD_105"));
			B.Put(EDuelOwner::Player, TEXT("Minor Goblin Official"), EDuelZone::SpellTrap, true);
			B.Setup.OpponentLp = 3000;
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Minor Goblin Official"));
			B.PassTurn();
			Check(B.Foe().LP == 2500, TEXT("Minor Goblin Official burns a weakened opponent"));
		}
		{
			FBoard B(Db, TEXT("CARD_106"));
			B.Put(EDuelOwner::Player, TEXT("Chain Burst"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Ojama Trio"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ojama Trio"));
			Check(B.Me().LP == 7000, TEXT("Chain Burst taxes Traps"));
		}
		{
			FBoard B(Db, TEXT("CARD_107"));
			B.Put(EDuelOwner::Player, TEXT("Bottomless Shifting Sand"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Spells, TEXT("Bottomless Shifting Sand")), TEXT("Bottomless Shifting Sand swallows the strongest monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_108"));
			B.Setup.PlayerHand = { B.Card(TEXT("Decayed Commander")), B.Card(TEXT("Zombie Tiger")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Decayed Commander")), {}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Zombie Tiger")) || B.Has(B.Me().Spells, TEXT("Zombie Tiger")), TEXT("Tactics: Decayed Commander calls Zombie Tiger"));
		}
		{
			FBoard B(Db, TEXT("CARD_109"));
			B.Put(EDuelOwner::Player, TEXT("Call of the Haunted"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Ancient Gear Golem")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Call of the Haunted"));
			Check(B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && !B.Has(B.Me().Monsters, TEXT("Ancient Gear Golem")), TEXT("Ancient Gear Golem cannot be Special Summoned"));
		}
	}

	void TestCardScripts(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		TestCardScripts1(Db, Check);
		TestCardScripts2(Db, Check);
		TestCardScripts3(Db, Check);
		TestCardScripts4(Db, Check);
		TestCardScripts5(Db, Check);
	}
}
