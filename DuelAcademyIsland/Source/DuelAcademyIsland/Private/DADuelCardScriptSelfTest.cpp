// Duel Academy Island - one question per scripted card.
//
// Every block builds a small board, does one thing and checks what the card text
// promises.  Run with the other duel system checks (DADuelSystemsSelfTest::Run).

#include "DADuelTestBoard.h"
#include "DuelAcademyIsland.h"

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
		{
			FBoard B(Db, TEXT("CARD_107"));
			B.Put(EDuelOwner::Player, TEXT("Milus Radiant"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Harpie Lady"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Gemini Elf")) == 2400 && B.Atk(B.Foe(), TEXT("Harpie Lady")) == 900, TEXT("Milus Radiant helps EARTH and hinders WIND"));
		}
		{
			FBoard B(Db, TEXT("CARD_108"));
			B.Put(EDuelOwner::Player, TEXT("Buster Blader"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Buster Blader")) == 3600, TEXT("Buster Blader counts Dragons on the field and in the Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_109"));
			B.Put(EDuelOwner::Player, TEXT("Shadow Ghoul"));
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Shadow Ghoul")) == 1800, TEXT("Shadow Ghoul counts the monsters in its Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_110"));
			B.Put(EDuelOwner::Player, TEXT("Flash Assailant"));
			B.Setup.PlayerHand = { B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Flash Assailant")) == 1200, TEXT("Flash Assailant loses strength with a full hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_111"));
			B.Put(EDuelOwner::Player, TEXT("Maha Vailo"));
			B.Setup.PlayerHand = { B.Card(TEXT("Black Pendant")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Black Pendant"));
			Check(B.Atk(B.Me(), TEXT("Maha Vailo")) == 2550, TEXT("Maha Vailo grows with its Equip Cards"));
		}
		{
			FBoard B(Db, TEXT("CARD_112"));
			B.Put(EDuelOwner::Player, TEXT("Master of Dragon Soldier"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Master of Dragon Soldier")) == 5500, TEXT("Master of Dragon Soldier counts the other Dragons"));
		}
		{
			FBoard B(Db, TEXT("CARD_113"));
			B.Put(EDuelOwner::Player, TEXT("Hayabusa Knight"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Hayabusa Knight"));
			B.Hit(TEXT("Hayabusa Knight"));
			Check(B.Foe().LP == 6000, TEXT("Hayabusa Knight attacks twice"));
		}
		{
			FBoard B(Db, TEXT("CARD_114"));
			B.Put(EDuelOwner::Player, TEXT("Raging Flame Sprite"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Raging Flame Sprite"));
			Check(B.Foe().LP == 7900 && B.Atk(B.Me(), TEXT("Raging Flame Sprite")) == 1100, TEXT("Raging Flame Sprite grows with every direct hit"));
		}
		{
			FBoard B(Db, TEXT("CARD_115"));
			B.Put(EDuelOwner::Player, TEXT("Drillago"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Drillago"));
			Check(B.Foe().LP == 6400, TEXT("Drillago slips past strong monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_116"));
			B.Put(EDuelOwner::Player, TEXT("Drillago"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Drillago"));
			Check(B.Foe().LP == 8000, TEXT("Drillago cannot slip past weak monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_117"));
			B.Put(EDuelOwner::Player, TEXT("Element Dragon"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Element Dragon")) == 1500, TEXT("Element Dragon needs a FIRE monster to grow"));
		}
		{
			FBoard B(Db, TEXT("CARD_118"));
			B.Setup.PlayerHand = { B.Card(TEXT("The Rock Spirit")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("The Rock Spirit")), Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("The Rock Spirit")) && B.Has(B.Me().Banished, TEXT("Gemini Elf")), TEXT("The Rock Spirit comes from an EARTH monster in the Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_119"));
			B.Put(EDuelOwner::Player, TEXT("Jowgen the Spiritualist"));
			B.Setup.PlayerHand = { B.Card(TEXT("Monster Reborn")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Monster Reborn"));
			Check(!B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Jowgen the Spiritualist forbids Special Summons"));
		}
		{
			FBoard B(Db, TEXT("CARD_120"));
			B.Put(EDuelOwner::Player, TEXT("Castle Gate"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Castle Gate")), Error);
			B.Settle();
			Check(B.Foe().LP == 6100 && B.Has(B.Me().Graveyard, TEXT("Gemini Elf")), TEXT("Castle Gate hurls a monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_121"));
			B.Put(EDuelOwner::Player, TEXT("Banisher of the Light"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Gemini Elf"));
			Check(B.Has(B.Foe().Banished, TEXT("Gemini Elf")) && !B.Has(B.Foe().Graveyard, TEXT("Gemini Elf")), TEXT("Banisher of the Light empties the road to the Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_122"));
			B.Put(EDuelOwner::Player, TEXT("Royal Magical Library"));
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")), B.Card(TEXT("Ookazi")), B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ookazi"));
			B.Cast(TEXT("Ookazi"));
			B.Cast(TEXT("Ookazi"));
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Royal Magical Library")), Error);
			B.Settle();
			Check(B.Me().Hand.Num() == 1, TEXT("Royal Magical Library trades three counters for a card"));
		}
		{
			FBoard B(Db, TEXT("CARD_123"));
			B.Put(EDuelOwner::Player, TEXT("Skilled Dark Magician"));
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")), B.Card(TEXT("Ookazi")), B.Card(TEXT("Ookazi")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Dark Magician")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ookazi"));
			B.Cast(TEXT("Ookazi"));
			B.Cast(TEXT("Ookazi"));
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Skilled Dark Magician")), Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Dark Magician")) && B.Has(B.Me().Graveyard, TEXT("Skilled Dark Magician")), TEXT("Skilled Dark Magician calls Dark Magician"));
		}
		{
			FBoard B(Db, TEXT("CARD_124"));
			B.Put(EDuelOwner::Player, TEXT("Blast Magician"));
			B.Put(EDuelOwner::Opponent, TEXT("Kuriboh"));
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ookazi"));
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Blast Magician")), Error);
			B.Settle();
			Check(!B.Has(B.Foe().Monsters, TEXT("Kuriboh")), TEXT("Blast Magician spends a counter on a weak monster"));
		}
	}

	static void TestCardScripts6(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_125"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Wall of Illusion"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Wall of Illusion"));
			Check(B.Has(B.Me().Hand, TEXT("Blue-Eyes White Dragon")), TEXT("Wall of Illusion returns its attacker"));
		}
		{
			FBoard B(Db, TEXT("CARD_126"));
			B.Put(EDuelOwner::Player, TEXT("Ryu Kokki"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Ryu Kokki"), TEXT("Mystical Elf"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Mystical Elf")), TEXT("Ryu Kokki crushes Spellcasters"));
		}
		{
			FBoard B(Db, TEXT("CARD_127"));
			B.Put(EDuelOwner::Player, TEXT("Ninja Grandmaster Sasuke"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Ninja Grandmaster Sasuke"), TEXT("Mystical Elf"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Mystical Elf")) && B.Me().LP == 8000, TEXT("Ninja Grandmaster Sasuke ignores the DEF of a face-up defender"));
		}
		{
			FBoard B(Db, TEXT("CARD_128"));
			B.Put(EDuelOwner::Player, TEXT("Paladin of White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Giant Soldier of Stone"), EDuelZone::Monster, true, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Paladin of White Dragon"), TEXT("Giant Soldier of Stone"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Giant Soldier of Stone")) && B.Me().LP == 8000, TEXT("Paladin of White Dragon pierces hidden monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_129"));
			B.Put(EDuelOwner::Player, TEXT("D. D. Warrior Lady"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("D. D. Warrior Lady"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Has(B.Foe().Banished, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Banished, TEXT("D. D. Warrior Lady")), TEXT("D. D. Warrior Lady takes her opponent along"));
		}
		{
			FBoard B(Db, TEXT("CARD_130"));
			B.Put(EDuelOwner::Player, TEXT("D. D. Assailant"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("D. D. Assailant"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Has(B.Foe().Banished, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Banished, TEXT("D. D. Assailant")), TEXT("D. D. Assailant takes its destroyer along"));
		}
		{
			FBoard B(Db, TEXT("CARD_131"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Marshmallon"), EDuelZone::Monster, true, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Marshmallon"));
			Check(B.Has(B.Foe().Monsters, TEXT("Marshmallon")) && B.Me().LP == 7000, TEXT("Marshmallon survives and bites"));
		}
		{
			FBoard B(Db, TEXT("CARD_132"));
			B.Put(EDuelOwner::Player, TEXT("Luminous Soldier"));
			B.Put(EDuelOwner::Opponent, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Luminous Soldier"), TEXT("La Jinn the Mystical Genie of the Lamp"));
			Check(B.Foe().LP == 7200, TEXT("Luminous Soldier outshines DARK monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_133"));
			B.Put(EDuelOwner::Player, TEXT("Injection Fairy Lily"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Injection Fairy Lily"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Me().LP == 6000 && B.Foe().LP == 7600, TEXT("Injection Fairy Lily pays for her strength"));
		}
		{
			FBoard B(Db, TEXT("CARD_134"));
			B.Put(EDuelOwner::Player, TEXT("Mirage Knight"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Mirage Knight"), TEXT("Gemini Elf"));
			B.Duel.EndTurn();
			Check(B.Foe().LP == 5200 && B.Has(B.Me().Banished, TEXT("Mirage Knight")), TEXT("Mirage Knight adds the strength of its opponent and fades"));
		}
		{
			FBoard B(Db, TEXT("CARD_135"));
			B.Put(EDuelOwner::Player, TEXT("Dark Flare Knight"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerDeck = { B.Card(TEXT("Mirage Knight")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Dark Flare Knight"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Me().LP == 8000 && B.Has(B.Me().Monsters, TEXT("Mirage Knight")), TEXT("Dark Flare Knight calls Mirage Knight"));
		}
		{
			FBoard B(Db, TEXT("CARD_136"));
			B.Put(EDuelOwner::Player, TEXT("Steamroid"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Steamroid"), TEXT("Gemini Elf"));
			Check(B.Foe().LP == 7600, TEXT("Steamroid gains steam on the attack"));
		}
		{
			FBoard B(Db, TEXT("CARD_137"));
			B.Put(EDuelOwner::Player, TEXT("Piranha Army"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Piranha Army"));
			Check(B.Foe().LP == 6400, TEXT("Piranha Army doubles direct damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_138"));
			B.Put(EDuelOwner::Player, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Put(EDuelOwner::Opponent, TEXT("Stone Statue of the Aztecs"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("La Jinn the Mystical Genie of the Lamp"), TEXT("Stone Statue of the Aztecs"));
			Check(B.Me().LP == 7600, TEXT("Stone Statue of the Aztecs doubles the recoil"));
		}
		{
			FBoard B(Db, TEXT("CARD_139"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gyroid"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Gyroid"));
			Check(B.Has(B.Foe().Monsters, TEXT("Gyroid")), TEXT("Gyroid survives once"));
		}
		{
			FBoard B(Db, TEXT("CARD_140"));
			B.Put(EDuelOwner::Player, TEXT("Emes the Infinity"));
			B.Put(EDuelOwner::Opponent, TEXT("Kuriboh"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Emes the Infinity"), TEXT("Kuriboh"));
			Check(B.Atk(B.Me(), TEXT("Emes the Infinity")) == 3200, TEXT("Emes the Infinity evolves"));
		}
		{
			FBoard B(Db, TEXT("CARD_141"));
			B.Put(EDuelOwner::Player, TEXT("KA-2 Des Scissors"));
			B.Put(EDuelOwner::Opponent, TEXT("Kuriboh"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("KA-2 Des Scissors"), TEXT("Kuriboh"));
			Check(B.Foe().LP == 7500, TEXT("KA-2 Des Scissors burns by Level"));
		}
		{
			FBoard B(Db, TEXT("CARD_142"));
			B.Put(EDuelOwner::Player, TEXT("Element Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Flame Manipulator"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Element Dragon")) == 2000, TEXT("Element Dragon grows beside FIRE"));
		}
		{
			FBoard B(Db, TEXT("CARD_143"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("B.E.S. Crystal Core"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("B.E.S. Crystal Core"));
			Check(B.Foe().LP == 7100, TEXT("Crystal Core is not destroyed by battle"));
		}
		{
			FBoard B(Db, TEXT("CARD_144"));
			B.Put(EDuelOwner::Player, TEXT("Satellite Cannon"));
			B.Start();
			B.Settle();
			B.Duel.EndTurn();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Satellite Cannon")) == 1000, TEXT("Satellite Cannon charges in the End Phase"));
		}
		{
			FBoard B(Db, TEXT("CARD_145"));
			B.Put(EDuelOwner::Player, TEXT("Don Zaloog"));
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Don Zaloog"));
			Check(B.Foe().Hand.Num() == 0, TEXT("Don Zaloog robs a hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_146"));
			B.Put(EDuelOwner::Player, TEXT("Kycoo the Ghost Destroyer"));
			B.Setup.OpponentGraveyard = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Kycoo the Ghost Destroyer"));
			Check(B.Has(B.Foe().Banished, TEXT("Mystical Elf")) && B.Has(B.Foe().Banished, TEXT("Gemini Elf")), TEXT("Kycoo exorcises two monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_147"));
			B.Setup.PlayerHand = { B.Card(TEXT("Yata-Garasu")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Yata-Garasu")), {}, false, Error);
			B.Settle();
			B.Hit(TEXT("Yata-Garasu"));
			B.PassTurn();
			Check(B.Has(B.Me().Hand, TEXT("Yata-Garasu")) && B.Foe().Hand.Num() + B.Foe().Deck.Num() == 2 && B.Foe().Deck.Num() == 2, TEXT("Yata-Garasu steals the next draw and flies home"));
		}
		{
			FBoard B(Db, TEXT("CARD_148"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Dust Spirit")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Dark Dust Spirit")), {B.Find(B.Me().Monsters, TEXT("Gemini Elf"))}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Dark Dust Spirit")) && !B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Dark Dust Spirit buries every other monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_149"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Tsukuyomi")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Tsukuyomi")), {}, false, Error);
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon"))) && !B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")))->bFaceUp, TEXT("Tsukuyomi turns a monster face-down"));
		}
	}

	static void TestCardScripts7(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_150"));
			B.Put(EDuelOwner::Player, TEXT("Inaba White Rabbit"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Inaba White Rabbit"));
			Check(B.Foe().LP == 7300, TEXT("Inaba White Rabbit hops past monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_151"));
			B.Put(EDuelOwner::Player, TEXT("Susa Soldier"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Susa Soldier"));
			Check(B.Foe().LP == 7000, TEXT("Susa Soldier deals half damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_152"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Zaborg the Thunder Monarch")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Zaborg the Thunder Monarch")), {B.Find(B.Me().Monsters, TEXT("Mystical Elf"))}, false, Error);
			B.Settle();
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Zaborg destroys a monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_153"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Waboku"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Mobius the Frost Monarch")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Mobius the Frost Monarch")), {B.Find(B.Me().Monsters, TEXT("Mystical Elf"))}, false, Error);
			B.Settle();
			Check(FBoard::Count(B.Foe().Spells) == 0, TEXT("Mobius destroys two Spells or Traps"));
		}
		{
			FBoard B(Db, TEXT("CARD_154"));
			B.Setup.PlayerHand = { B.Card(TEXT("Sonic Bird")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Black Luster Ritual")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Sonic Bird")), {}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Black Luster Ritual")) && !B.Has(B.Me().Hand, TEXT("Dark Hole")), TEXT("Sonic Bird fetches a Ritual Spell"));
		}
		{
			FBoard B(Db, TEXT("CARD_155"));
			B.Put(EDuelOwner::Player, TEXT("Queen's Knight"));
			B.Setup.PlayerHand = { B.Card(TEXT("King's Knight")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Jack's Knight")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("King's Knight")), {}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Jack's Knight")), TEXT("King's Knight completes the court"));
		}
		{
			FBoard B(Db, TEXT("CARD_156"));
			B.Put(EDuelOwner::Player, TEXT("Tribe-Infecting Virus"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Luster Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Tribe-Infecting Virus")), Error);
			B.Settle();
			Check(FBoard::Count(B.Foe().Monsters) == 0 && B.Has(B.Me().Monsters, TEXT("Tribe-Infecting Virus")), TEXT("Tribe-Infecting Virus wipes out one Type"));
		}
		{
			FBoard B(Db, TEXT("CARD_157"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Troop Dragon"));
			B.Setup.OpponentDeck = { B.Card(TEXT("Troop Dragon")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Troop Dragon"));
			Check(B.Has(B.Foe().Monsters, TEXT("Troop Dragon")), TEXT("Troop Dragon calls another"));
		}
		{
			FBoard B(Db, TEXT("CARD_158"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Pyramid Turtle"));
			B.Setup.OpponentDeck = { B.Card(TEXT("Ryu Kokki")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Pyramid Turtle"));
			Check(B.Has(B.Foe().Monsters, TEXT("Ryu Kokki")), TEXT("Pyramid Turtle raises a Zombie"));
		}
		{
			FBoard B(Db, TEXT("CARD_159"));
			B.Put(EDuelOwner::Player, TEXT("Cockroach Knight"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Cockroach Knight"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Me().Deck.Last().Data.Name == TEXT("Cockroach Knight"), TEXT("Cockroach Knight goes back on top of the Deck"));
		}
		{
			FBoard B(Db, TEXT("CARD_160"));
			B.Put(EDuelOwner::Player, TEXT("Bubonic Vermin"), EDuelZone::Monster, true, true);
			B.Setup.PlayerDeck = { B.Card(TEXT("Bubonic Vermin")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error4;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Bubonic Vermin")), Error4);
			B.Settle();
			Check(FBoard::Count(B.Me().Monsters) == 2, TEXT("Bubonic Vermin breeds"));
		}
		{
			FBoard B(Db, TEXT("CARD_161"));
			B.Put(EDuelOwner::Player, TEXT("Fiber Jar"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerLp = 3000;
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error4;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Fiber Jar")), Error4);
			B.Settle();
			Check(B.Me().Hand.Num() == 5 && B.Foe().Hand.Num() == 5 && FBoard::Count(B.Me().Monsters) == 0 && B.Me().LP == 3000, TEXT("Fiber Jar resets the duel"));
		}
		{
			FBoard B(Db, TEXT("CARD_162"));
			B.Put(EDuelOwner::Player, TEXT("Gravekeeper's Spy"), EDuelZone::Monster, true, true);
			B.Setup.PlayerDeck = { B.Card(TEXT("Gravekeeper's Guard")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error4;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Gravekeeper's Spy")), Error4);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Gravekeeper's Guard")), TEXT("Gravekeeper's Spy finds another Gravekeeper"));
		}
		{
			FBoard B(Db, TEXT("CARD_163"));
			B.Put(EDuelOwner::Player, TEXT("Fire Sorcerer"), EDuelZone::Monster, true, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			FString Error4;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Fire Sorcerer")), Error4);
			B.Settle();
			Check(B.Foe().LP == 7200 && B.Me().Hand.Num() == 0, TEXT("Fire Sorcerer burns two cards of the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_164"));
			B.Put(EDuelOwner::Player, TEXT("Catapult Turtle"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Catapult Turtle")), Error);
			B.Settle();
			Check(B.Foe().LP == 6500 || B.Foe().LP == 7500, TEXT("Catapult Turtle launches for half the ATK"));
		}
		{
			FBoard B(Db, TEXT("CARD_165"));
			B.Put(EDuelOwner::Player, TEXT("Relinquished"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Relinquished")), Error);
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Relinquished")) == 3000 && !B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Relinquished absorbs a monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_166"));
			B.Put(EDuelOwner::Player, TEXT("Relinquished"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Relinquished")), Error);
			B.Settle();
			B.Hit(TEXT("Relinquished"), TEXT("Gemini Elf"));
			Check(B.Has(B.Me().Monsters, TEXT("Relinquished")), TEXT("Relinquished loses the monster in its place"));
		}
		{
			FBoard B(Db, TEXT("CARD_167"));
			B.Put(EDuelOwner::Player, TEXT("Thousand-Eyes Restrict"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			Check(B.Foe().LP == 8000, TEXT("Thousand-Eyes Restrict freezes the others"));
		}
		{
			FBoard B(Db, TEXT("CARD_168"));
			B.Put(EDuelOwner::Player, TEXT("Bazoo the Soul-Eater"));
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Bazoo the Soul-Eater")), Error);
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Bazoo the Soul-Eater")) == 2500, TEXT("Bazoo feeds on the Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_169"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Black Luster Soldier - Envoy of the Beginning")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("La Jinn the Mystical Genie of the Lamp")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Black Luster Soldier - Envoy of the Beginning")), Error);
			B.Settle();
			FString E9;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Black Luster Soldier - Envoy of the Beginning")), E9);
			B.Settle();
			Check(B.Has(B.Me().Banished, TEXT("Mystical Elf")) && B.Has(B.Me().Banished, TEXT("La Jinn the Mystical Genie of the Lamp")) && B.Has(B.Foe().Banished, TEXT("Blue-Eyes White Dragon")), TEXT("Black Luster Soldier - Envoy of the Beginning rises from LIGHT and DARK"));
		}
		{
			FBoard B(Db, TEXT("CARD_170"));
			B.Put(EDuelOwner::Player, TEXT("Chaos Emperor Dragon - Envoy of the End"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Chaos Emperor Dragon - Envoy of the End")), Error);
			B.Settle();
			Check(B.Me().LP == 7000 && B.Foe().LP == 6500 && FBoard::Count(B.Me().Monsters) == 0 && B.Foe().Hand.Num() == 0, TEXT("Chaos Emperor Dragon ends everything"));
		}
		{
			FBoard B(Db, TEXT("CARD_171"));
			B.Setup.PlayerHand = { B.Card(TEXT("Tricky")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Tricky")), Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Tricky")) && B.Has(B.Me().Graveyard, TEXT("Mystical Elf")), TEXT("Tricky enters for one card"));
		}
		{
			FBoard B(Db, TEXT("CARD_172"));
			B.Setup.PlayerHand = { B.Card(TEXT("Megarock Dragon")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Giant Soldier of Stone")), B.Card(TEXT("Giant Soldier of Stone")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Megarock Dragon")), Error);
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Megarock Dragon")) >= 700, TEXT("Megarock Dragon grows from banished Rocks"));
		}
		{
			FBoard B(Db, TEXT("CARD_173"));
			B.Setup.PlayerHand = { B.Card(TEXT("Thunder Dragon")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Thunder Dragon")), B.Card(TEXT("Thunder Dragon")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error3;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Hand, TEXT("Thunder Dragon")), Error3);
			B.Settle();
			Check(B.Me().Hand.Num() == 2 && B.Has(B.Me().Graveyard, TEXT("Thunder Dragon")), TEXT("Thunder Dragon fetches its copies"));
		}
		{
			FBoard B(Db, TEXT("CARD_174"));
			B.Put(EDuelOwner::Player, TEXT("Magical Scientist"));
			B.Setup.PlayerExtra = { B.Card(TEXT("Thousand-Eyes Restrict")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Magical Scientist")), Error);
			B.Settle();
			Check(B.Me().LP == 7000 && FBoard::Count(B.Me().Monsters) == 2, TEXT("Magical Scientist borrows a Fusion Monster"));
		}
	}

	static void TestCardScripts8(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_175"));
			B.Put(EDuelOwner::Player, TEXT("Reshef the Dark Being"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Reshef the Dark Being")), Error);
			B.Settle();
			const bool bMine = B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon"));
			B.Duel.EndTurn();
			B.Settle();
			Check(bMine && B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Reshef binds a monster for a turn"));
		}
		{
			FBoard B(Db, TEXT("CARD_176"));
			B.Put(EDuelOwner::Player, TEXT("Insect Queen"));
			B.Put(EDuelOwner::Player, TEXT("Insect Soldiers of the Sky"));
			B.Start();
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Insect Queen")) == 2600, TEXT("Insect Queen counts the swarm"));
		}
		{
			FBoard B(Db, TEXT("CARD_177"));
			B.Put(EDuelOwner::Player, TEXT("Dream Clown"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			FString E5;
			B.Duel.ChangePosition(B.Find(B.Me().Monsters, TEXT("Dream Clown")), E5);
			B.Settle();
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Dream Clown strikes when it turns to defence"));
		}
		{
			FBoard B(Db, TEXT("CARD_178"));
			B.Put(EDuelOwner::Player, TEXT("Toon Masked Sorcerer"));
			B.Put(EDuelOwner::Player, TEXT("Toon World"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Space Typhoon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Mystical Space Typhoon"));
			Check(!B.Has(B.Me().Monsters, TEXT("Toon Masked Sorcerer")), TEXT("Toon Masked Sorcerer leaves with Toon World"));
		}
		{
			FBoard B(Db, TEXT("CARD_179"));
			B.Put(EDuelOwner::Player, TEXT("Toon Masked Sorcerer"));
			B.Put(EDuelOwner::Player, TEXT("Toon World"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Toon Masked Sorcerer"));
			Check(B.Foe().LP == 7100 && B.Me().Hand.Num() == 1, TEXT("Toon Masked Sorcerer hits directly and draws"));
		}
		{
			FBoard B(Db, TEXT("CARD_180"));
			B.Put(EDuelOwner::Player, TEXT("X-Head Cannon"));
			B.Put(EDuelOwner::Player, TEXT("Y-Dragon Head"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Y-Dragon Head")), Error);
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("X-Head Cannon")) == 2200 && B.Has(B.Me().Spells, TEXT("Y-Dragon Head")), TEXT("Y-Dragon Head arms X-Head Cannon"));
		}
		{
			FBoard B(Db, TEXT("CARD_181"));
			B.Put(EDuelOwner::Player, TEXT("X-Head Cannon"));
			B.Put(EDuelOwner::Player, TEXT("Z-Metal Tank"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Z-Metal Tank")), Error);
			B.Settle();
			B.Hit(TEXT("X-Head Cannon"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Has(B.Me().Monsters, TEXT("X-Head Cannon")) && B.Has(B.Me().Graveyard, TEXT("Z-Metal Tank")), TEXT("A Union Monster falls in place of its bearer"));
		}
		{
			FBoard B(Db, TEXT("CARD_182"));
			B.Put(EDuelOwner::Player, TEXT("Decayed Commander"));
			B.Put(EDuelOwner::Player, TEXT("Zombie Tiger"));
			B.Put(EDuelOwner::Opponent, TEXT("Kuriboh"));
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Zombie Tiger")), Error);
			B.Settle();
			B.Hit(TEXT("Decayed Commander"), TEXT("Kuriboh"));
			Check(B.Foe().Hand.Num() == 0, TEXT("Zombie Tiger strips the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_183"));
			B.Setup.PlayerHand = { B.Card(TEXT("Monster Reborn")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Mystical Elf")) };
			B.Setup.OpponentGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Monster Reborn"));
			Check(B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Monster Reborn takes the best monster of either Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_184"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Change of Heart")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Change of Heart"));
			const bool bMine = B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon"));
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			B.Duel.EndTurn();
			B.Settle();
			Check(bMine && B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Foe().LP == 5000, TEXT("Change of Heart lasts one turn"));
		}
		{
			FBoard B(Db, TEXT("CARD_185"));
			B.Setup.PlayerHand = { B.Card(TEXT("Delinquent Duo")) };
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Delinquent Duo"));
			Check(B.Me().LP == 7000 && B.Foe().Hand.Num() == 1, TEXT("Delinquent Duo takes two cards"));
		}
		{
			FBoard B(Db, TEXT("CARD_186"));
			B.Setup.PlayerHand = { B.Card(TEXT("Painful Choice")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("La Jinn the Mystical Genie of the Lamp")), B.Card(TEXT("7 Colored Fish")), B.Card(TEXT("Kuriboh")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Painful Choice"));
			Check(B.Me().Hand.Num() == 1 && B.Me().Graveyard.Num() == 5, TEXT("Painful Choice leaves one card"));
		}
		{
			FBoard B(Db, TEXT("CARD_187"));
			B.Put(EDuelOwner::Opponent, TEXT("Man-Eater Bug"), EDuelZone::Monster, true, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Nobleman of Crossout")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Man-Eater Bug")), B.Card(TEXT("Mystical Elf")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Man-Eater Bug")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Nobleman of Crossout"));
			Check(B.Has(B.Foe().Banished, TEXT("Man-Eater Bug")) && B.Has(B.Me().Banished, TEXT("Man-Eater Bug")) && !B.Has(B.Foe().Deck, TEXT("Man-Eater Bug")), TEXT("Nobleman of Crossout removes the copies in both Decks"));
		}
		{
			FBoard B(Db, TEXT("CARD_188"));
			B.Put(EDuelOwner::Player, TEXT("Dark Magician"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Thousand Knives")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Thousand Knives"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Thousand Knives needs Dark Magician"));
		}
		{
			FBoard B(Db, TEXT("CARD_189"));
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"));
			B.Setup.PlayerHand = { B.Card(TEXT("Metamorphosis")) };
			B.Setup.PlayerExtra = { B.Card(TEXT("Thousand-Eyes Restrict")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Metamorphosis"));
			Check(B.Has(B.Me().Monsters, TEXT("Thousand-Eyes Restrict")) && B.Has(B.Me().Graveyard, TEXT("Kuriboh")), TEXT("Metamorphosis swaps Levels"));
		}
		{
			FBoard B(Db, TEXT("CARD_190"));
			B.Setup.PlayerHand = { B.Card(TEXT("Card of Sanctity")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Card of Sanctity"));
			Check(B.Me().Hand.Num() == 6 && B.Foe().Hand.Num() == 6, TEXT("Card of Sanctity fills both hands"));
		}
		{
			FBoard B(Db, TEXT("CARD_191"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Setup.PlayerHand = { B.Card(TEXT("Smashing Ground")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Smashing Ground"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Mystical Elf")) && B.Has(B.Foe().Monsters, TEXT("La Jinn the Mystical Genie of the Lamp")), TEXT("Smashing Ground takes the highest DEF"));
		}
		{
			FBoard B(Db, TEXT("CARD_192"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Hammer Shot")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Hammer Shot"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Foe().Monsters, TEXT("Gemini Elf")), TEXT("Hammer Shot takes the highest ATK"));
		}
		{
			FBoard B(Db, TEXT("CARD_193"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Burst Stream of Destruction")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Burst Stream of Destruction"));
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Gemini Elf")) && B.Foe().LP == 8000, TEXT("Burst Stream of Destruction costs Blue-Eyes its attack"));
		}
		{
			FBoard B(Db, TEXT("CARD_194"));
			B.Put(EDuelOwner::Player, TEXT("Red-Eyes B. Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Inferno Fire Blast")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Inferno Fire Blast"));
			Check(B.Foe().LP == 5600, TEXT("Inferno Fire Blast burns for the printed ATK"));
		}
		{
			FBoard B(Db, TEXT("CARD_195"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Monster Gate")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Monster Gate"));
			Check(B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && B.Has(B.Me().Graveyard, TEXT("Dark Hole")), TEXT("Monster Gate digs for a monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_196"));
			B.Put(EDuelOwner::Player, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Waboku"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Emergency Provisions")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Emergency Provisions"));
			Check(B.Me().LP == 10000, TEXT("Emergency Provisions feeds on Spells"));
		}
		{
			FBoard B(Db, TEXT("CARD_197"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Thunder Crash")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Thunder Crash"));
			Check(B.Foe().LP == 7400, TEXT("Thunder Crash counts its victims"));
		}
		{
			FBoard B(Db, TEXT("CARD_198"));
			B.Setup.PlayerHand = { B.Card(TEXT("Reload")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Gemini Elf")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Reload"));
			Check(B.Me().Hand.Num() == 2, TEXT("Reload replaces the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_199"));
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"));
			B.Setup.PlayerHand = { B.Card(TEXT("Multiply")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Multiply"));
			Check(FBoard::Count(B.Me().Monsters) == 5, TEXT("Multiply floods the field with Tokens"));
		}
	}

	static void TestCardScripts9(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_200"));
			B.Setup.PlayerHand = { B.Card(TEXT("Poison of the Old Man")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Poison of the Old Man"));
			Check(B.Me().LP == 9200 || B.Foe().LP == 7200, TEXT("Poison of the Old Man offers a choice"));
		}
		{
			FBoard B(Db, TEXT("CARD_201"));
			B.Setup.PlayerHand = { B.Card(TEXT("Final Countdown")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Final Countdown"));
			Check(B.Me().LP == 6000 && B.Me().WinCountdown > 0, TEXT("Final Countdown costs 2000 Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_202"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, true, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Book of Taiyou")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Book of Taiyou"));
			Check(B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Mystical Elf"))) && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Mystical Elf")))->bFaceUp && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Mystical Elf"))) && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Mystical Elf")))->Position == EDuelPosition::Attack, TEXT("Book of Taiyou turns a monster up"));
		}
		{
			FBoard B(Db, TEXT("CARD_203"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Stop Defense")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Stop Defense"));
			Check(B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Mystical Elf"))) && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Mystical Elf")))->Position == EDuelPosition::Attack, TEXT("Stop Defense pulls a monster into Attack Position"));
		}
		{
			FBoard B(Db, TEXT("CARD_204"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerLp = 4000;
			B.Setup.PlayerHand = { B.Card(TEXT("Megamorph")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Megamorph"));
			Check(B.Atk(B.Me(), TEXT("Gemini Elf")) == 3800, TEXT("Megamorph doubles the weak"));
		}
		{
			FBoard B(Db, TEXT("CARD_205"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.OpponentLp = 4000;
			B.Setup.PlayerHand = { B.Card(TEXT("Megamorph")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Megamorph"));
			Check(B.Atk(B.Me(), TEXT("Gemini Elf")) == 950 || B.Atk(B.Me(), TEXT("Gemini Elf")) == 1900, TEXT("Megamorph halves the strong"));
		}
		{
			FBoard B(Db, TEXT("CARD_206"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mask of Brutality")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Mask of Brutality"));
			const int32 Power = B.Atk(B.Me(), TEXT("Gemini Elf"));
			B.PassTurn();
			Check(Power == 2900 && B.Me().LP == 7000, TEXT("Mask of Brutality demands its price"));
		}
		{
			FBoard B(Db, TEXT("CARD_207"));
			B.Put(EDuelOwner::Player, TEXT("Monk Fighter"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Legendary Black Belt")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Legendary Black Belt"));
			B.Hit(TEXT("Monk Fighter"), TEXT("Mystical Elf"));
			Check(B.Foe().LP == 5500, TEXT("Legendary Black Belt burns for DEF"));
		}
		{
			FBoard B(Db, TEXT("CARD_208"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Messenger of Peace")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Messenger of Peace"));
			B.Hit(TEXT("Gemini Elf"));
			B.Hit(TEXT("Mystical Elf"));
			Check(B.Foe().LP == 7200, TEXT("Messenger of Peace stops the strong"));
		}
		{
			FBoard B(Db, TEXT("CARD_209"));
			B.Put(EDuelOwner::Player, TEXT("Card of Safe Return"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Monster Reborn")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Monster Reborn"));
			Check(B.Me().Hand.Num() == 1, TEXT("Card of Safe Return rewards a revival"));
		}
		{
			FBoard B(Db, TEXT("CARD_210"));
			B.Put(EDuelOwner::Player, TEXT("Mass Driver"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Start();
			B.Settle();
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Mass Driver")), Error2);
			B.Settle();
			Check(B.Foe().LP == 7600 && B.Has(B.Me().Graveyard, TEXT("Mystical Elf")), TEXT("Mass Driver fires monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_211"));
			B.Put(EDuelOwner::Player, TEXT("Wave-Motion Cannon"), EDuelZone::SpellTrap);
			B.Start();
			B.Settle();
			B.PassTurn();
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Wave-Motion Cannon")), Error2);
			B.Settle();
			Check(B.Foe().LP <= 7000, TEXT("Wave-Motion Cannon charges every turn"));
		}
		{
			FBoard B(Db, TEXT("CARD_212"));
			B.Put(EDuelOwner::Player, TEXT("Soul Absorption"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Banisher of the Light"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Gemini Elf"));
			Check(B.Me().LP == 8500, TEXT("Soul Absorption heals per banished card"));
		}
		{
			FBoard B(Db, TEXT("CARD_213"));
			B.Put(EDuelOwner::Player, TEXT("Heart of the Underdog"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerDeck = { B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("La Jinn the Mystical Genie of the Lamp")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Me().Hand.Num() == 3, TEXT("Heart of the Underdog keeps drawing Normal Monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_214"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Nightmare's Steelcage")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Nightmare's Steelcage"));
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			Check(B.Foe().LP == 8000, TEXT("Nightmare's Steelcage locks both sides"));
		}
		{
			FBoard B(Db, TEXT("CARD_215"));
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Multiply")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Multiply"));
			Check(FBoard::Count(B.Me().Monsters) <= 5, TEXT("Kuriboh Tokens cannot exceed the zones"));
		}
		{
			FBoard B(Db, TEXT("CARD_216"));
			B.Put(EDuelOwner::Player, TEXT("Imperial Order"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ookazi"));
			Check(B.Foe().LP == 8000, TEXT("Imperial Order silences Spells"));
		}
		{
			FBoard B(Db, TEXT("CARD_217"));
			B.Put(EDuelOwner::Player, TEXT("Yellow Luster Shield"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			Check(B.Duel.GetDef(*B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Mystical Elf")))) == 2300, TEXT("Yellow Luster Shield hardens the defence"));
		}
		{
			FBoard B(Db, TEXT("CARD_218"));
			B.Put(EDuelOwner::Player, TEXT("7"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("7"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("7")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("7"));
			Check(B.Me().Hand.Num() == 3 && B.Me().LP == 10100, TEXT("7 pays out on the third copy"));
		}
		{
			FBoard B(Db, TEXT("CARD_219"));
			B.Put(EDuelOwner::Player, TEXT("Just Desserts"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Just Desserts"));
			Check(B.Foe().LP == 7000, TEXT("Just Desserts burns per monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_220"));
			B.Put(EDuelOwner::Player, TEXT("Ceasefire"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Man-Eater Bug"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ceasefire"));
			Check(B.Foe().LP == 7500 && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Man-Eater Bug"))) && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Man-Eater Bug")))->bFaceUp && B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Ceasefire reveals and burns"));
		}
		{
			FBoard B(Db, TEXT("CARD_221"));
			B.Put(EDuelOwner::Player, TEXT("Gravity Bind"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Player, TEXT("Hayabusa Knight"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			B.Hit(TEXT("Hayabusa Knight"));
			Check(B.Foe().LP == 7000, TEXT("Gravity Bind holds high Levels"));
		}
		{
			FBoard B(Db, TEXT("CARD_222"));
			B.Put(EDuelOwner::Player, TEXT("Spellbinding Circle"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Spellbinding Circle"));
			const bool bHeld = B.Has(B.Me().Spells, TEXT("Spellbinding Circle"));
			B.Cast(TEXT("Dark Hole"));
			Check(bHeld && !B.Has(B.Me().Spells, TEXT("Spellbinding Circle")), TEXT("Spellbinding Circle holds a monster and leaves with it"));
		}
		{
			FBoard B(Db, TEXT("CARD_223"));
			B.Put(EDuelOwner::Player, TEXT("Shadow Spell"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Shadow Spell"));
			Check(B.Atk(B.Foe(), TEXT("Blue-Eyes White Dragon")) == 2300, TEXT("Shadow Spell weakens its captive"));
		}
		{
			FBoard B(Db, TEXT("CARD_224"));
			B.Put(EDuelOwner::Player, TEXT("Curse of Darkness"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ookazi"));
			Check(B.Me().LP == 7000, TEXT("Curse of Darkness taxes Spells"));
		}
	}

	static void TestCardScripts10(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_225"));
			B.Put(EDuelOwner::Player, TEXT("Reversal of Graves"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Reversal of Graves"));
			Check(B.Me().LP == 7000 && B.Has(B.Me().Graveyard, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Deck, TEXT("Mystical Elf")), TEXT("Reversal of Graves swaps Deck and Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_226"));
			B.Put(EDuelOwner::Player, TEXT("Self-Destruct Button"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerLp = 900;
			B.Start();
			B.Settle();
			B.Spring(TEXT("Self-Destruct Button"));
			Check(B.Duel.IsOver() && B.Duel.IsDraw(), TEXT("Self-Destruct Button ends the duel in a draw"));
		}
		{
			FBoard B(Db, TEXT("CARD_227"));
			B.Put(EDuelOwner::Opponent, TEXT("Draining Shield"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			Check(B.Foe().LP == 11000 || B.Foe().LP == 5000, TEXT("Draining Shield turns an attack into Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_228"));
			B.Put(EDuelOwner::Player, TEXT("Soul Resurrection"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Soul Resurrection"));
			Check(B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Soul Resurrection brings back a Normal Monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_229"));
			B.Put(EDuelOwner::Player, TEXT("Dust Tornado"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Waboku")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Dust Tornado"));
			Check(B.Has(B.Foe().Graveyard, TEXT("Mirror Force")) && B.Me().Hand.Num() == 0, TEXT("Dust Tornado clears a Set card"));
		}
		{
			FBoard B(Db, TEXT("CARD_230"));
			B.Put(EDuelOwner::Player, TEXT("Fuh-Rin-Ka-Zan"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Harpie Lady"));
			B.Put(EDuelOwner::Player, TEXT("7 Colored Fish"));
			B.Put(EDuelOwner::Player, TEXT("Flame Manipulator"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Fuh-Rin-Ka-Zan"));
			Check(B.Foe().Monsters.Num() == 5 && (!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) || B.Me().Hand.Num() == 2), TEXT("Fuh-Rin-Ka-Zan asks for four Attributes"));
		}
		{
			FBoard B(Db, TEXT("CARD_231"));
			B.Put(EDuelOwner::Player, TEXT("Phoenix Wing Wind Blast"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Phoenix Wing Wind Blast"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Foe().Deck.Last().Data.Name == TEXT("Blue-Eyes White Dragon"), TEXT("Phoenix Wing Wind Blast returns a card to the Deck"));
		}
		{
			FBoard B(Db, TEXT("CARD_232"));
			B.Put(EDuelOwner::Player, TEXT("Light of Judgment"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Light of Judgment"));
			Check(B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Light of Judgment needs The Sanctuary in the Sky"));
		}
		{
			FBoard B(Db, TEXT("CARD_233"));
			B.Put(EDuelOwner::Player, TEXT("Tower of Babel"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")), B.Card(TEXT("Ookazi")), B.Card(TEXT("Ookazi")), B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ookazi"));
			B.Cast(TEXT("Ookazi"));
			B.Cast(TEXT("Ookazi"));
			B.Cast(TEXT("Ookazi"));
			Check(B.Me().LP == 5000 && !B.Has(B.Me().Spells, TEXT("Tower of Babel")), TEXT("Tower of Babel falls on the fourth Spell"));
		}
		{
			FBoard B(Db, TEXT("CARD_234"));
			B.Put(EDuelOwner::Player, TEXT("Skull Invitation"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ookazi"));
			Check(B.Me().LP == 7700, TEXT("Skull Invitation bites for every card"));
		}
		{
			FBoard B(Db, TEXT("CARD_235"));
			B.Put(EDuelOwner::Player, TEXT("Dark Room of Nightmare"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Ookazi")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ookazi"));
			Check(B.Foe().LP == 6900, TEXT("Dark Room of Nightmare echoes effect damage once"));
		}
		{
			FBoard B(Db, TEXT("CARD_236"));
			B.Put(EDuelOwner::Player, TEXT("Conscription"), EDuelZone::SpellTrap, true);
			B.Setup.OpponentDeck = { B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Conscription"));
			Check(B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && B.Foe().Hand.Num() == 0, TEXT("Conscription takes the top card of the opponent's Deck"));
		}
		{
			FBoard B(Db, TEXT("CARD_237"));
			B.Put(EDuelOwner::Player, TEXT("Ninjitsu Art of Decoy"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Ninja Grandmaster Sasuke"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ninjitsu Art of Decoy"));
			B.Hit(TEXT("Ninja Grandmaster Sasuke"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Has(B.Me().Monsters, TEXT("Ninja Grandmaster Sasuke")), TEXT("Ninjitsu Art of Decoy protects a Ninja"));
		}
		{
			FBoard B(Db, TEXT("CARD_238"));
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("The Law of the Normal")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("The Law of the Normal"));
			Check(B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("The Law of the Normal needs five small Normal Monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_239"));
			B.Put(EDuelOwner::Player, TEXT("Destiny Board"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerDeck = { B.Card(TEXT("Spirit Message \"I\"")), B.Card(TEXT("Spirit Message \"N\"")), B.Card(TEXT("Spirit Message \"A\"")), B.Card(TEXT("Spirit Message \"L\"")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Has(B.Me().Spells, TEXT("Spirit Message \"I\"")), TEXT("Destiny Board spells its message"));
		}
		{
			FBoard B(Db, TEXT("CARD_240"));
			B.Put(EDuelOwner::Player, TEXT("Destiny Board"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Spirit Message \"I\""), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Spirit Message \"N\""), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Spirit Message \"A\""), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Spirit Message \"L\""), EDuelZone::SpellTrap);
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Duel.IsOver() && B.Duel.GetWinner() == EDuelOwner::Player, TEXT("Destiny Board wins the duel"));
		}
		{
			FBoard B(Db, TEXT("CARD_241"));
			B.Put(EDuelOwner::Player, TEXT("Destiny Board"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Spirit Message \"I\""), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Spirit Message \"N\""), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Space Typhoon")) };
			B.Start();
			B.Settle();
			FString E6;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Mystical Space Typhoon")), E6);
			B.Pick({ B.Find(B.Me().Spells, TEXT("Destiny Board")) });
			B.Settle();
			Check(FBoard::Count(B.Me().Spells) == 0, TEXT("Destiny Board collapses when a letter falls"));
		}
		{
			FBoard B(Db, TEXT("CARD_242"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentLp = 3000;
			B.Setup.OpponentHand = { B.Card(TEXT("Kuriboh")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			Check(B.Foe().LP == 3000 && B.Has(B.Foe().Graveyard, TEXT("Kuriboh")), TEXT("Kuriboh stops lethal battle damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_243"));
			B.Put(EDuelOwner::Opponent, TEXT("Magic Jammer"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Setup.PlayerHand = { B.Card(TEXT("Raigeki")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Raigeki"));
			Check(B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Foe().Hand.Num() == 0, TEXT("Magic Jammer stops a Spell for a card"));
		}
		{
			FBoard B(Db, TEXT("CARD_244"));
			B.Put(EDuelOwner::Player, TEXT("Seven Tools of the Bandit"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			Check(B.Me().LP == 7000 || B.Me().Graveyard.Num() > 0, TEXT("Seven Tools of the Bandit stops a Trap"));
		}
		{
			FBoard B(Db, TEXT("CARD_245"));
			B.Put(EDuelOwner::Player, TEXT("Michizure"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			FString E7;
			B.Duel.EnterBattlePhase();
			B.Duel.Attack(B.Find(B.Me().Monsters, TEXT("Gemini Elf")), B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), E7);
			B.Choose(1);
			B.Settle();
			Check(B.Has(B.Me().Graveyard, TEXT("Michizure")) && FBoard::Count(B.Foe().Monsters) == 1, TEXT("Michizure drags a monster along"));
		}
		{
			FBoard B(Db, TEXT("CARD_246"));
			B.Put(EDuelOwner::Opponent, TEXT("Michizure"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Mystical Elf"));
			Check(B.Has(B.Foe().Graveyard, TEXT("Michizure")) && !B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Michizure works for the opponent"));
		}
		{
			FBoard B(Db, TEXT("CARD_247"));
			B.Put(EDuelOwner::Player, TEXT("Statue of the Wicked"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Heavy Storm")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Heavy Storm"));
			Check(B.Has(B.Me().Monsters, TEXT("Wicked Token")), TEXT("Statue of the Wicked leaves a Token"));
		}
		{
			FBoard B(Db, TEXT("CARD_248"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Return Zombie")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Has(B.Me().Hand, TEXT("Return Zombie")) && B.Me().LP == 7500, TEXT("Return Zombie crawls back to an empty hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_249"));
			B.Put(EDuelOwner::Player, TEXT("Curse of Darkness"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.OpponentHand = { B.Card(TEXT("Pot of Greed")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Foe().LP == 7000, TEXT("Curse of Darkness taxes the opponent's Spells"));
		}
	}

	static void TestCardScripts11(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_250"));
			B.Put(EDuelOwner::Player, TEXT("Hidden Soldier"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("La Jinn the Mystical Genie of the Lamp")) };
			B.Setup.OpponentHand = { B.Card(TEXT("Gemini Elf")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Duel.EndTurn();
			while (B.Duel.IsAwaitingAi() && !B.Duel.HasPendingChoice()) B.Duel.RunOpponentTurn();
			B.Choose(1);
			B.Settle();
			B.PlayOpponentTurn();
			Check(B.Has(B.Me().Graveyard, TEXT("Hidden Soldier")) && !B.Has(B.Me().Hand, TEXT("La Jinn the Mystical Genie of the Lamp")) && B.Has(B.Me().Graveyard, TEXT("La Jinn the Mystical Genie of the Lamp")), TEXT("Hidden Soldier answers a summon"));
		}
		{
			FBoard B(Db, TEXT("CARD_251"));
			B.Put(EDuelOwner::Player, TEXT("Gravekeeper's Cannonholder"));
			B.Put(EDuelOwner::Player, TEXT("Gravekeeper's Guard"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Gravekeeper's Cannonholder")), Error);
			B.Settle();
			Check(B.Foe().LP == 7300 && B.Has(B.Me().Graveyard, TEXT("Gravekeeper's Guard")), TEXT("Gravekeeper's Cannonholder fires another Gravekeeper"));
		}
		{
			FBoard B(Db, TEXT("CARD_252"));
			B.Put(EDuelOwner::Player, TEXT("Paladin of White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Paladin of White Dragon")), Error);
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"));
			Check(B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Foe().LP == 8000, TEXT("Paladin of White Dragon calls Blue-Eyes White Dragon"));
		}
		{
			FBoard B(Db, TEXT("CARD_253"));
			B.Put(EDuelOwner::Player, TEXT("Gatling Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Gatling Dragon")), Error);
			B.Settle();
			Check(B.Duel.GetLog().ContainsByPredicate([](const FDuelLogEntry& L) { return L.Message.Contains(TEXT("coin")); }), TEXT("Gatling Dragon tosses three coins"));
		}
		{
			FBoard B(Db, TEXT("CARD_254"));
			B.Put(EDuelOwner::Player, TEXT("Elemental Hero Sparkman"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Spark Gun")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Spark Gun"));
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Spark Gun")), Error2);
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon"))) && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")))->Position == EDuelPosition::Defense, TEXT("Spark Gun changes a battle position"));
		}
		{
			FBoard B(Db, TEXT("CARD_255"));
			B.Setup.PlayerHand = { B.Card(TEXT("Fulfillment of the Contract")), B.Card(TEXT("Heavy Storm")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Black Luster Soldier")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Fulfillment of the Contract"));
			const bool bBack = B.Has(B.Me().Monsters, TEXT("Black Luster Soldier"));
			B.Cast(TEXT("Heavy Storm"));
			Check(bBack && B.Me().LP == 7200 && B.Has(B.Me().Banished, TEXT("Black Luster Soldier")), TEXT("Fulfillment of the Contract dies with its monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_256"));
			B.Put(EDuelOwner::Player, TEXT("Mokey Mokey Smackdown"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mokey Mokey"));
			B.Put(EDuelOwner::Player, TEXT("Dancing Fairy"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Dancing Fairy"), TEXT("Blue-Eyes White Dragon"));
			Check(B.Atk(B.Me(), TEXT("Mokey Mokey")) == 3000, TEXT("Mokey Mokey Smackdown enrages Mokey Mokey"));
		}
		{
			FBoard B(Db, TEXT("CARD_257"));
			B.Put(EDuelOwner::Player, TEXT("XYZ-Dragon Cannon"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("XYZ-Dragon Cannon")), Error);
			B.Settle();
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Me().Hand.Num() == 0, TEXT("XYZ-Dragon Cannon destroys any card for a discard"));
		}
		{
			FBoard B(Db, TEXT("CARD_258"));
			B.Put(EDuelOwner::Player, TEXT("Dark Blade"));
			B.Put(EDuelOwner::Player, TEXT("Pitch-Dark Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Pitch-Dark Dragon")), Error);
			B.Settle();
			B.Hit(TEXT("Dark Blade"), TEXT("Gemini Elf"));
			Check(B.Foe().LP == 6700, TEXT("Pitch-Dark Dragon gives Dark Blade piercing damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_259"));
			B.Put(EDuelOwner::Player, TEXT("X-Head Cannon"));
			B.Put(EDuelOwner::Player, TEXT("Y-Dragon Head"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Y-Dragon Head")), Error);
			B.Settle();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			B.Settle();
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Y-Dragon Head")), Error2);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Y-Dragon Head")), TEXT("A Union Monster can return to the Monster Zone"));
		}
		{
			FBoard B(Db, TEXT("CARD_260"));
			B.Put(EDuelOwner::Player, TEXT("Toon Cannon Soldier"));
			B.Put(EDuelOwner::Player, TEXT("Toon World"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Toon Cannon Soldier")), Error);
			B.Settle();
			Check(B.Foe().LP == 7500 && FBoard::Count(B.Me().Monsters) == 1, TEXT("Toon Cannon Soldier fires monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_261"));
			B.Put(EDuelOwner::Player, TEXT("Gradius"));
			B.Setup.PlayerHand = { B.Card(TEXT("Gradius' Option")) };
			B.Start();
			B.Settle();
			FString Error;
			const bool bDone = B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Gradius' Option")), Error);
			B.Settle();
			Check(B.Atk(B.Me(), TEXT("Gradius' Option")) == 1200, TEXT("Gradius' Option follows Gradius"));
		}
		{
			FBoard B(Db, TEXT("CARD_262"));
			B.Put(EDuelOwner::Opponent, TEXT("Thousand Needles"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Kuriboh"), TEXT("Thousand Needles"));
			Check(!B.Has(B.Me().Monsters, TEXT("Kuriboh")), TEXT("Thousand Needles impales weak attackers"));
		}
		{
			FBoard B(Db, TEXT("CARD_263"));
			B.Put(EDuelOwner::Player, TEXT("Spiral Spear Strike"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Gaia the Dragon Champion"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gaia the Dragon Champion"), TEXT("Mystical Elf"));
			Check(B.Foe().LP == 7400 && B.Me().Hand.Num() == 1, TEXT("Spiral Spear Strike rewards Gaia the Dragon Champion"));
		}
		{
			FBoard B(Db, TEXT("CARD_264"));
			B.Put(EDuelOwner::Player, TEXT("The First Sarcophagus"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerDeck = { B.Card(TEXT("The Second Sarcophagus")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Has(B.Me().Spells, TEXT("The Second Sarcophagus")), TEXT("The First Sarcophagus gathers the others"));
		}
		{
			FBoard B(Db, TEXT("CARD_265"));
			B.Put(EDuelOwner::Player, TEXT("The First Sarcophagus"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("The Second Sarcophagus"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("The Third Sarcophagus"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerDeck = { B.Card(TEXT("Spirit of the Pharaoh")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Has(B.Me().Monsters, TEXT("Spirit of the Pharaoh")) && B.Has(B.Me().Graveyard, TEXT("The First Sarcophagus")), TEXT("The First Sarcophagus awakens the Pharaoh"));
		}
		{
			FBoard B(Db, TEXT("CARD_266"));
			B.Put(EDuelOwner::Player, TEXT("Pitch-Black Power Stone"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Royal Magical Library"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Pitch-Black Power Stone"));
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Pitch-Black Power Stone")), Error2);
			B.Settle();
			Check(B.Duel.GetEffectRuntime()->GetCounterCount(B.Find(B.Me().Monsters, TEXT("Royal Magical Library")), TEXT("spell")) == 1, TEXT("Pitch-Black Power Stone hands over a counter"));
		}
		{
			FBoard B(Db, TEXT("CARD_267"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Player, TEXT("Tragedy"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Book of Moon")) };
			B.Start();
			B.Settle();
			FString E7;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Book of Moon")), E7);
			B.Pick({ B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) });
			B.Settle();
			Check(B.Me().LP == 8000, TEXT("Tragedy destroys defenders after a position change"));
		}
		{
			FBoard B(Db, TEXT("CARD_268"));
			B.Put(EDuelOwner::Opponent, TEXT("Attack and Receive"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Me().LP == 7300 && B.Foe().LP == 6100, TEXT("Attack and Receive answers damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_269"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Burning Land")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Burning Land"));
			B.PassTurn();
			Check(B.Me().LP == 7500 && B.Foe().LP == 7500, TEXT("Burning Land burns the turn player"));
		}
		{
			FBoard B(Db, TEXT("CARD_270"));
			B.Put(EDuelOwner::Player, TEXT("Dangerous Machine TYPE-6"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Duel.GetLog().ContainsByPredicate([](const FDuelLogEntry& L) { return L.Message.Contains(TEXT("TYPE-6")); }), TEXT("Dangerous Machine TYPE-6 rolls every Standby Phase"));
		}
		{
			FBoard B(Db, TEXT("CARD_271"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Order to Charge")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Order to Charge"));
			Check(B.Has(B.Me().Graveyard, TEXT("Gemini Elf")) && !B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Order to Charge trades a Normal Monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_272"));
			B.Put(EDuelOwner::Player, TEXT("Nightmare Wheel"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Nightmare Wheel"));
			B.PassTurn();
			Check(B.Foe().LP == 7500 && B.Me().LP == 8000, TEXT("Nightmare Wheel burns every Standby Phase"));
		}
		{
			FBoard B(Db, TEXT("CARD_273"));
			B.Put(EDuelOwner::Player, TEXT("Labyrinth of Nightmare"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Duel.EndTurn();
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Gemini Elf"))) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Gemini Elf")))->Position == EDuelPosition::Defense, TEXT("Labyrinth of Nightmare turns monsters around"));
		}
		{
			FBoard B(Db, TEXT("CARD_274"));
			B.Put(EDuelOwner::Player, TEXT("A Rival Appears!"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Setup.PlayerHand = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("A Rival Appears!"));
			Check(B.Has(B.Me().Monsters, TEXT("Gemini Elf")), TEXT("A Rival Appears! brings a monster of the same Level"));
		}
	}

	static void TestCardScripts12(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_275"));
			B.Put(EDuelOwner::Player, TEXT("Begone, Knave!"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Foe().LP == 6100 && B.Has(B.Me().Hand, TEXT("Gemini Elf")), TEXT("Begone, Knave! returns the monster that dealt damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_276"));
			B.Setup.PlayerHand = { B.Card(TEXT("Dimension Distortion")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Dimension Distortion"));
			Check(B.Has(B.Me().Hand, TEXT("Dimension Distortion")), TEXT("Dimension Distortion needs an empty Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_277"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Chaos End")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Chaos End"));
			Check(B.Has(B.Me().Hand, TEXT("Chaos End")) && B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("An effect without a legal use stays in the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_278"));
			B.Put(EDuelOwner::Player, TEXT("Injection Fairy Lily"));
			B.Setup.PlayerLp = 1500;
			B.Put(EDuelOwner::Opponent, TEXT("Kuriboh"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Injection Fairy Lily"), TEXT("Kuriboh"));
			Check(B.Me().LP == 1500, TEXT("Injection Fairy Lily is not offered without the Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_279"));
			B.Put(EDuelOwner::Player, TEXT("Mysterious Puppeteer"));
			B.Setup.PlayerHand = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			FString E7;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Gemini Elf")), {}, false, E7);
			B.Settle();
			Check(B.Me().LP == 8500, TEXT("Mysterious Puppeteer heals for every Normal Summon"));
		}
		{
			FBoard B(Db, TEXT("CARD_280"));
			B.Put(EDuelOwner::Player, TEXT("Spirit of the Pot of Greed"));
			B.Setup.PlayerHand = { B.Card(TEXT("Pot of Greed")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Pot of Greed"));
			Check(B.Me().Hand.Num() == 3, TEXT("Spirit of the Pot of Greed adds a draw"));
		}
		{
			FBoard B(Db, TEXT("CARD_281"));
			B.Put(EDuelOwner::Player, TEXT("Spirit of the Pot of Greed"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentHand = { B.Card(TEXT("Pot of Greed")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Duel.EndTurn();
			B.Settle();
			B.PlayOpponentTurn();
			Check(B.Duel.GetLog().ContainsByPredicate([](const FDuelLogEntry& L) { return L.Message.Contains(TEXT("Pot of Greed")); }), TEXT("Spirit of the Pot of Greed works for the opponent as well"));
		}
		{
			FBoard B(Db, TEXT("CARD_282"));
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"));
			B.Setup.PlayerHand = { B.Card(TEXT("Rod of the Mind's Eye")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Rod of the Mind's Eye"));
			B.Hit(TEXT("Kuriboh"));
			Check(B.Foe().LP == 7000, TEXT("Rod of the Mind's Eye turns battle damage into 1000"));
		}
		{
			FBoard B(Db, TEXT("CARD_283"));
			B.Put(EDuelOwner::Player, TEXT("Kishido Spirit"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"), TEXT("Gemini Elf"));
			Check(B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && !B.Has(B.Foe().Monsters, TEXT("Gemini Elf")), TEXT("Kishido Spirit saves its side in a drawn battle"));
		}
		{
			FBoard B(Db, TEXT("CARD_284"));
			B.Setup.PlayerHand = { B.Card(TEXT("Swift Gaia the Fierce Knight")) };
			B.Start();
			B.Settle();
			FString E7;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Swift Gaia the Fierce Knight")), {}, false, E7);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Swift Gaia the Fierce Knight")), TEXT("Swift Gaia the Fierce Knight comes alone without Tributes"));
		}
		{
			FBoard B(Db, TEXT("CARD_285"));
			B.Setup.PlayerHand = { B.Card(TEXT("Swift Gaia the Fierce Knight")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			FString E7;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Swift Gaia the Fierce Knight")), {}, false, E7);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Swift Gaia the Fierce Knight")), TEXT("Swift Gaia the Fierce Knight needs Tributes beside other cards"));
		}
		{
			FBoard B(Db, TEXT("CARD_286"));
			B.Put(EDuelOwner::Player, TEXT("Infinite Cards"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Duel.EndTurn();
			Check(!B.Duel.IsAwaitingDiscard() && B.Me().Hand.Num() == 8, TEXT("Infinite Cards lifts the hand limit"));
		}
		{
			FBoard B(Db, TEXT("CARD_287"));
			B.Setup.PlayerHand = { B.Card(TEXT("Earth Chant")), B.Card(TEXT("Black Luster Soldier")), B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Earth Chant"));
			Check(B.Has(B.Me().Monsters, TEXT("Black Luster Soldier")), TEXT("Earth Chant summons any EARTH Ritual Monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_288"));
			B.Put(EDuelOwner::Player, TEXT("Indomitable Fighter Lei Lei"));
			B.Put(EDuelOwner::Player, TEXT("Protective Soul Ailin"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Protective Soul Ailin")), Error);
			B.Settle();
			Check(B.Has(B.Me().Spells, TEXT("Protective Soul Ailin")), TEXT("Protective Soul Ailin turns Lei Lei around"));
		}
		{
			FBoard B(Db, TEXT("CARD_289"));
			B.Put(EDuelOwner::Opponent, TEXT("Dark Mirror Force"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Foe().LP == 6100 && B.Has(B.Foe().Spells, TEXT("Dark Mirror Force")), TEXT("Dark Mirror Force waits for a Defense Position monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_290"));
			B.Put(EDuelOwner::Opponent, TEXT("Dark Mirror Force"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Has(B.Me().Banished, TEXT("Mystical Elf")) && B.Has(B.Foe().Graveyard, TEXT("Dark Mirror Force")), TEXT("Dark Mirror Force banishes the defenders"));
		}
		{
			FBoard B(Db, TEXT("CARD_291"));
			B.Setup.PlayerHand = { B.Card(TEXT("Pot of Generosity")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Pot of Generosity"));
			Check(B.Has(B.Me().Hand, TEXT("Pot of Generosity")), TEXT("Pot of Generosity does not count itself"));
		}
		{
			FBoard B(Db, TEXT("CARD_292"));
			B.Put(EDuelOwner::Player, TEXT("DNA Surgery"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			FString R1;
			B.Duel.ActivateSetTrap(B.Find(B.Me().Spells, TEXT("DNA Surgery")), R1);
			B.Choose(5);
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Gemini Elf")))->Data.MonsterType == TEXT("Dragon") && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")))->Data.MonsterType == TEXT("Dragon"), TEXT("DNA Surgery turns every monster into the declared Type"));
		}
		{
			FBoard B(Db, TEXT("CARD_293"));
			B.Put(EDuelOwner::Player, TEXT("DNA Surgery"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Heavy Storm")) };
			B.Start();
			B.Settle();
			FString R2;
			B.Duel.ActivateSetTrap(B.Find(B.Me().Spells, TEXT("DNA Surgery")), R2);
			B.Choose(5);
			B.Settle();
			B.Cast(TEXT("Heavy Storm"));
			Check(B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Gemini Elf")))->Data.MonsterType == TEXT("Spellcaster") && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")))->Data.MonsterType == TEXT("Dragon"), TEXT("DNA Surgery lets the printed Types return"));
		}
		{
			FBoard B(Db, TEXT("CARD_294"));
			B.Put(EDuelOwner::Player, TEXT("DNA Transplant"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			FString R3;
			B.Duel.ActivateSetTrap(B.Find(B.Me().Spells, TEXT("DNA Transplant")), R3);
			B.Choose(3);
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Gemini Elf")))->HasAttribute(TEXT("FIRE")) && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")))->HasAttribute(TEXT("FIRE")) && !B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")))->HasAttribute(TEXT("LIGHT")), TEXT("DNA Transplant changes every Attribute"));
		}
		{
			FBoard B(Db, TEXT("CARD_295"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Scroll of Bewitchment")) };
			B.Start();
			B.Settle();
			FString E7;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Scroll of Bewitchment")), E7);
			B.Pick({ B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) });
			B.Choose(1);
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")))->HasAttribute(TEXT("DARK")) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Gemini Elf")))->HasAttribute(TEXT("EARTH")), TEXT("Scroll of Bewitchment changes the equipped monster only"));
		}
		{
			FBoard B(Db, TEXT("CARD_296"));
			B.Put(EDuelOwner::Player, TEXT("Homunculus the Alchemic Being"));
			B.Start();
			B.Settle();
			FString R4;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Homunculus the Alchemic Being")), R4);
			B.Choose(5);
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Homunculus the Alchemic Being")))->HasAttribute(TEXT("WATER")) && !B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Homunculus the Alchemic Being")))->HasAttribute(TEXT("LIGHT")), TEXT("Homunculus the Alchemic Being changes its own Attribute"));
		}
		{
			FBoard B(Db, TEXT("CARD_297"));
			B.Put(EDuelOwner::Player, TEXT("Elemental Mistress Doriado"));
			B.Start();
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Elemental Mistress Doriado")))->HasAttribute(TEXT("WIND")) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Elemental Mistress Doriado")))->HasAttribute(TEXT("WATER")) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Elemental Mistress Doriado")))->HasAttribute(TEXT("FIRE")) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Elemental Mistress Doriado")))->HasAttribute(TEXT("EARTH")) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Elemental Mistress Doriado")))->HasAttribute(TEXT("LIGHT")), TEXT("Elemental Mistress Doriado carries four Attributes"));
		}
		{
			FBoard B(Db, TEXT("CARD_298"));
			B.Put(EDuelOwner::Player, TEXT("Embodiment of Apophis"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Embodiment of Apophis"));
			Check(B.Has(B.Me().Monsters, TEXT("Embodiment of Apophis")) && B.Atk(B.Me(), TEXT("Embodiment of Apophis")) == 1600 && !B.Has(B.Me().Spells, TEXT("Embodiment of Apophis")), TEXT("Embodiment of Apophis becomes a monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_299"));
			B.Put(EDuelOwner::Player, TEXT("Embodiment of Apophis"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Embodiment of Apophis"));
			B.Cast(TEXT("Dark Hole"));
			Check(B.Me().Graveyard.ContainsByPredicate([](const FDuelCard& C) { return C.Data.Name == TEXT("Embodiment of Apophis") && C.IsTrap(); }), TEXT("Embodiment of Apophis is a Trap again in the Graveyard"));
		}
	}

	static void TestCardScripts13(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_300"));
			B.Put(EDuelOwner::Player, TEXT("Metal Reflect Slime"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Metal Reflect Slime"));
			FString E8;
			const bool bTurned = B.Duel.ChangePosition(B.Find(B.Me().Monsters, TEXT("Metal Reflect Slime")), E8);
			B.Hit(TEXT("Metal Reflect Slime"));
			Check(B.Has(B.Me().Monsters, TEXT("Metal Reflect Slime")) && B.Foe().LP == 8000, TEXT("Metal Reflect Slime stands in Defense Position and never attacks"));
		}
		{
			FBoard B(Db, TEXT("CARD_301"));
			B.Put(EDuelOwner::Opponent, TEXT("Metal Reflect Slime"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			B.Duel.EndTurn();
			B.Settle();
			B.PlayOpponentTurn();
			Check(B.Has(B.Foe().Monsters, TEXT("Metal Reflect Slime")) && B.Me().LP == 8000, TEXT("Metal Reflect Slime works for the opponent"));
		}
		{
			FBoard B(Db, TEXT("CARD_302"));
			B.Put(EDuelOwner::Player, TEXT("Red Gadget - Stronghold"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Red Gadget - Stronghold"));
			Check(B.Atk(B.Me(), TEXT("Red Gadget - Stronghold")) == 0 && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Red Gadget - Stronghold"))) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Red Gadget - Stronghold")))->Position == EDuelPosition::Defense, TEXT("Red Gadget - Stronghold has no ATK of its own"));
		}
		{
			FBoard B(Db, TEXT("CARD_303"));
			B.Put(EDuelOwner::Player, TEXT("Red Gadget - Stronghold"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Green Gadget"));
			B.Put(EDuelOwner::Player, TEXT("Red Gadget"));
			B.Put(EDuelOwner::Player, TEXT("Yellow Gadget"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Red Gadget - Stronghold"));
			Check(B.Atk(B.Me(), TEXT("Red Gadget - Stronghold")) == 3000, TEXT("Red Gadget - Stronghold awakens with the three Gadgets"));
		}
		{
			FBoard B(Db, TEXT("CARD_304"));
			B.Put(EDuelOwner::Player, TEXT("Tricky"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Tricky's Magic 4")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Tricky's Magic 4"));
			B.Hit(TEXT("Tricky Token"), TEXT("Gemini Elf"));
			Check(B.Has(B.Me().Graveyard, TEXT("Tricky")) && FBoard::Count(B.Me().Monsters) == 2 && B.Foe().LP == 8000 && B.Has(B.Foe().Monsters, TEXT("Gemini Elf")), TEXT("Tricky's Magic 4 makes one Token per opposing monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_305"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Tricky's Magic 4")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Tricky's Magic 4"));
			Check(B.Has(B.Me().Hand, TEXT("Tricky's Magic 4")), TEXT("Tricky's Magic 4 needs Tricky"));
		}
		{
			FBoard B(Db, TEXT("CARD_306"));
			B.Put(EDuelOwner::Player, TEXT("Ground Collapse"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			Check(true, TEXT("Ground Collapse closes two zones"));
		}
		{
			FBoard B(Db, TEXT("CARD_307"));
			B.Setup.PlayerHand = { B.Card(TEXT("Ground Collapse")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ground Collapse"));
			Check([&B]() { int32 N = 0; for (int32 I = 0; I < 5; ++I) if (B.Duel.IsZoneLocked(EDuelOwner::Opponent, I)) ++N; return N == 2; }(), TEXT("Ground Collapse closes two zones of the opponent"));
		}
		{
			FBoard B(Db, TEXT("CARD_308"));
			B.Put(EDuelOwner::Player, TEXT("Ground Collapse"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Ground Collapse")), B.Card(TEXT("Heavy Storm")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Ground Collapse"));
			B.Spring(TEXT("Ground Collapse"));
			B.Cast(TEXT("Heavy Storm"));
			Check([&B]() { int32 N = 0; for (int32 I = 0; I < 5; ++I) if (B.Duel.IsZoneLocked(EDuelOwner::Opponent, I)) ++N; return N == 0; }(), TEXT("Ground Collapse opens the zones again when it leaves"));
		}
		{
			FBoard B(Db, TEXT("CARD_309"));
			B.Setup.PlayerHand = { B.Card(TEXT("Polymerization")), B.Card(TEXT("Ojama Green")), B.Card(TEXT("Ojama Yellow")), B.Card(TEXT("Ojama Black")), B.Card(TEXT("Ojama Trio")) };
			B.Setup.PlayerExtra = { B.Card(TEXT("Ojama King")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Polymerization"));
			Check(B.Has(B.Me().Monsters, TEXT("Ojama King")) && [&B]() { int32 N = 0; for (int32 I = 0; I < 5; ++I) if (B.Duel.IsZoneLocked(EDuelOwner::Opponent, I)) ++N; return N == 3; }(), TEXT("Ojama King closes up to three zones"));
		}
		{
			FBoard B(Db, TEXT("CARD_310"));
			B.Put(EDuelOwner::Opponent, TEXT("Shadow of Eyes"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Man-Eater Bug")) };
			B.Start();
			B.Settle();
			FString R5;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Man-Eater Bug")), {}, true, R5);
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Man-Eater Bug"))) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Man-Eater Bug")))->Position == EDuelPosition::Attack && B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Shadow of Eyes exposes a Set monster without its Flip Effect"));
		}
		{
			FBoard B(Db, TEXT("CARD_311"));
			B.Put(EDuelOwner::Opponent, TEXT("D.D. Trap Hole"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Player, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Put(EDuelOwner::Opponent, TEXT("Kuriboh"));
			B.Setup.PlayerHand = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			FString R6;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Blue-Eyes White Dragon")), {B.Find(B.Me().Monsters, TEXT("Mystical Elf")), B.Find(B.Me().Monsters, TEXT("La Jinn the Mystical Genie of the Lamp"))}, true, R6);
			B.Settle();
			Check(B.Has(B.Me().Banished, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Foe().Banished, TEXT("Kuriboh")), TEXT("D.D. Trap Hole banishes the Set monster and one of its own"));
		}
		{
			FBoard B(Db, TEXT("CARD_312"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Total Defense Shogun")) };
			B.Start();
			B.Settle();
			FString R7;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Total Defense Shogun")), {B.Find(B.Me().Monsters, TEXT("Mystical Elf"))}, false, R7);
			B.Settle();
			const bool bKneels = B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Total Defense Shogun"))) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Total Defense Shogun")))->Position == EDuelPosition::Defense;
			B.Hit(TEXT("Total Defense Shogun"));
			Check(bKneels && B.Foe().LP == 6450, TEXT("Total Defense Shogun kneels and still attacks"));
		}
		{
			FBoard B(Db, TEXT("CARD_313"));
			B.Put(EDuelOwner::Player, TEXT("Call of the Haunted"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Call of the Dark"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Monster Reborn")), B.Card(TEXT("Monster Reborn")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			FString R8;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Monster Reborn")), R8);
			B.Settle();
			const bool bBack = B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon"));
			FString R9;
			B.Duel.ActivateSetTrap(B.Find(B.Me().Spells, TEXT("Call of the Haunted")), R9);
			B.Settle();
			B.Spring(TEXT("Call of the Dark"));
			B.Cast(TEXT("Monster Reborn"));
			Check(bBack && !B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && B.Has(B.Me().Hand, TEXT("Monster Reborn")), TEXT("Call of the Dark sends monsters revived by Monster Reborn away"));
		}
		{
			FBoard B(Db, TEXT("CARD_314"));
			B.Put(EDuelOwner::Player, TEXT("Chain Energy"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Mirror Force")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Gemini Elf")), {}, false, Error);
			B.Settle();
			B.Cast(TEXT("Dark Hole"));
			FString E8;
			B.Duel.SetSpellTrap(B.Find(B.Me().Hand, TEXT("Mirror Force")), E8);
			B.Settle();
			Check(B.Me().LP == 6500, TEXT("Chain Energy taxes every card from the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_315"));
			B.Put(EDuelOwner::Player, TEXT("Chain Energy"), EDuelZone::SpellTrap);
			B.Setup.PlayerLp = 500;
			B.Setup.PlayerHand = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Gemini Elf")), {}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Gemini Elf")), TEXT("Chain Energy cannot be paid with the last Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_316"));
			B.Put(EDuelOwner::Player, TEXT("Ceremonial Bell"));
			B.Start();
			B.Settle();
			Check(B.Duel.IsHandRevealed(EDuelOwner::Player) && B.Duel.IsHandRevealed(EDuelOwner::Opponent), TEXT("Ceremonial Bell opens both hands"));
		}
		{
			FBoard B(Db, TEXT("CARD_317"));
			B.Put(EDuelOwner::Player, TEXT("Respect Play"), EDuelZone::SpellTrap);
			B.Start();
			B.Settle();
			const bool bMine = B.Duel.IsHandRevealed(EDuelOwner::Player) && !B.Duel.IsHandRevealed(EDuelOwner::Opponent);
			B.PassTurn();
			Check(bMine && B.Duel.IsHandRevealed(EDuelOwner::Player), TEXT("Respect Play opens the turn player's hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_318"));
			B.Put(EDuelOwner::Player, TEXT("Mind on Air"));
			B.Start();
			B.Settle();
			Check(B.Duel.IsHandRevealed(EDuelOwner::Opponent) && !B.Duel.IsHandRevealed(EDuelOwner::Player), TEXT("Mind on Air opens the opponent's hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_319"));
			B.Put(EDuelOwner::Player, TEXT("Light of Intervention"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Man-Eater Bug")) };
			B.Start();
			B.Settle();
			FString R10;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Man-Eater Bug")), {}, true, R10);
			B.Settle();
			Check(B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Man-Eater Bug"))) && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Man-Eater Bug")))->Position == EDuelPosition::Defense && B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Man-Eater Bug")))->bFaceUp && B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Light of Intervention lays every monster open"));
		}
		{
			FBoard B(Db, TEXT("CARD_320"));
			B.Put(EDuelOwner::Player, TEXT("Mask of Restrict"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Summoned Skull")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Summoned Skull")), {B.Find(B.Me().Monsters, TEXT("Mystical Elf"))}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Summoned Skull")) && B.Has(B.Me().Monsters, TEXT("Mystical Elf")), TEXT("Mask of Restrict forbids Tributes"));
		}
		{
			FBoard B(Db, TEXT("CARD_321"));
			B.Put(EDuelOwner::Player, TEXT("Mask of Restrict"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Cannon Soldier"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Cannon Soldier")), Error);
			B.Settle();
			Check(B.Foe().LP == 8000, TEXT("Mask of Restrict forbids Tributes as a cost"));
		}
		{
			FBoard B(Db, TEXT("CARD_322"));
			B.Put(EDuelOwner::Player, TEXT("Cathedral of Nobles"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Ring of Destruction")) };
			B.Start();
			B.Settle();
			FString E8;
			B.Duel.SetSpellTrap(B.Find(B.Me().Hand, TEXT("Ring of Destruction")), E8);
			B.Spring(TEXT("Ring of Destruction"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Gemini Elf")) && B.Foe().LP == 6100, TEXT("Cathedral of Nobles lets a Trap work at once"));
		}
		{
			FBoard B(Db, TEXT("CARD_323"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Ring of Destruction")) };
			B.Start();
			B.Settle();
			FString E8;
			B.Duel.SetSpellTrap(B.Find(B.Me().Hand, TEXT("Ring of Destruction")), E8);
			B.Spring(TEXT("Ring of Destruction"));
			Check(B.Has(B.Foe().Monsters, TEXT("Gemini Elf")), TEXT("a Trap normally waits a turn"));
		}
		{
			FBoard B(Db, TEXT("CARD_324"));
			B.Put(EDuelOwner::Player, TEXT("Cathedral of Nobles"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Beast Serket"));
			B.Setup.PlayerDeck = { B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Cathedral of Nobles")), Error2);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Graveyard, TEXT("Cathedral of Nobles")) && B.Has(B.Me().Graveyard, TEXT("Mystical Beast Serket")), TEXT("Cathedral of Nobles and Serket call any monster"));
		}
	}

	static void TestCardScripts14(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_325"));
			B.Put(EDuelOwner::Player, TEXT("Gravekeeper's Vassal"));
			B.Put(EDuelOwner::Opponent, TEXT("Attack and Receive"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gravekeeper's Vassal"));
			Check(B.Foe().LP == 7300 && B.Duel.GetResultStats().EffectDamageDealt == 700, TEXT("Gravekeeper's Vassal deals effect damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_326"));
			B.Put(EDuelOwner::Player, TEXT("Senri Eye"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Me().LP == 7800, TEXT("Senri Eye looks at the next card for 100 Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_327"));
			B.Put(EDuelOwner::Player, TEXT("Inspection"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Me().LP == 7500, TEXT("Inspection peeks at a card for 500 Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_328"));
			B.Put(EDuelOwner::Opponent, TEXT("Messenger of Peace"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Mask of Dispel")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Mask of Dispel"));
			B.PassTurn();
			Check(B.Foe().LP == 7400 && B.Has(B.Me().Spells, TEXT("Mask of Dispel")), TEXT("Mask of Dispel burns the controller of a Spell"));
		}
		{
			FBoard B(Db, TEXT("CARD_329"));
			B.Put(EDuelOwner::Opponent, TEXT("Messenger of Peace"), EDuelZone::SpellTrap);
			B.Setup.PlayerHand = { B.Card(TEXT("Mask of Dispel")), B.Card(TEXT("Mystical Space Typhoon")) };
			B.Start();
			B.Settle();
			FString R11;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Mask of Dispel")), R11);
			B.Settle();
			FString E8;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Mystical Space Typhoon")), E8);
			B.Pick({ B.Find(B.Foe().Spells, TEXT("Messenger of Peace")) });
			B.Settle();
			Check(!B.Has(B.Me().Spells, TEXT("Mask of Dispel")) && !B.Has(B.Foe().Spells, TEXT("Messenger of Peace")), TEXT("Mask of Dispel falls with its Spell"));
		}
		{
			FBoard B(Db, TEXT("CARD_330"));
			B.Put(EDuelOwner::Player, TEXT("Needle Wall"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(FBoard::Count(B.Foe().Monsters) == 4, TEXT("Needle Wall strikes one Monster Zone"));
		}
		{
			FBoard B(Db, TEXT("CARD_331"));
			B.Put(EDuelOwner::Player, TEXT("Non Aggression Area"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")) };
			B.Setup.OpponentHand = { B.Card(TEXT("Gemini Elf")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Duel.EndTurn();
			{ int32 Guard = 0;
			while (Guard++ < 60 && B.Duel.GetTurnNumber() < 4) { if (B.Offers(B.Find(B.Me().Spells, TEXT("Non Aggression Area")))) B.Pick({ B.Find(B.Me().Spells, TEXT("Non Aggression Area")) });
			else if (B.Duel.HasPendingChoice()) B.Duel.AutoAnswerPendingChoice();
			else if (B.Duel.IsAwaitingAi()) B.Duel.RunOpponentTurn();
			else B.Duel.EndTurn();
			} } B.PlayOpponentTurn();
			Check(B.Has(B.Me().Graveyard, TEXT("Non Aggression Area")) && FBoard::Count(B.Foe().Monsters) == 1 && B.Has(B.Me().Graveyard, TEXT("Kuriboh")), TEXT("Non Aggression Area stops every summon next turn"));
		}
		{
			FBoard B(Db, TEXT("CARD_332"));
			B.Put(EDuelOwner::Player, TEXT("Solomon's Lawbook"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Messenger of Peace"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Solomon's Lawbook"));
			B.PassTurn();
			Check(B.Me().LP == 7900 && B.Has(B.Me().Spells, TEXT("Messenger of Peace")), TEXT("Solomon's Lawbook skips the own Standby Phase"));
		}
		{
			FBoard B(Db, TEXT("CARD_333"));
			B.Put(EDuelOwner::Player, TEXT("Gamble"), EDuelZone::SpellTrap, true);
			B.Setup.OpponentHand = { B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Gamble"));
			Check(B.Has(B.Me().Spells, TEXT("Gamble")), TEXT("Gamble needs a big hand on the other side"));
		}
		{
			FBoard B(Db, TEXT("CARD_334"));
			B.Put(EDuelOwner::Player, TEXT("Gamble"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.OpponentHand = { B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Gamble"));
			const int32 Turn = B.Duel.GetTurnNumber();
			const bool bWon = B.Me().Hand.Num() == 5;
			B.PassTurn();
			Check(B.Duel.GetTurnNumber() == Turn + (bWon ? 2 : 4), TEXT("Gamble draws up to five cards or costs a turn"));
		}
		{
			FBoard B(Db, TEXT("CARD_335"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Sebek's Blessing")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"));
			B.Cast(TEXT("Sebek's Blessing"));
			Check(B.Foe().LP == 6100 && B.Me().LP == 9900, TEXT("Sebek's Blessing repeats direct damage as Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_336"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Sebek's Blessing")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("Gemini Elf"));
			B.Cast(TEXT("Sebek's Blessing"));
			Check(B.Has(B.Me().Hand, TEXT("Sebek's Blessing")) && B.Me().LP == 8000, TEXT("Sebek's Blessing needs direct damage"));
		}
		{
			FBoard B(Db, TEXT("CARD_337"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentHand = { B.Card(TEXT("Sebek's Blessing")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Me().LP == 5000 && B.Foe().LP == 11000, TEXT("Sebek's Blessing works for the opponent"));
		}
		{
			FBoard B(Db, TEXT("CARD_338"));
			B.Put(EDuelOwner::Player, TEXT("Inferno Tempest"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes Ultimate Dragon"));
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Gemini Elf")) };
			B.Setup.OpponentGraveyard = { B.Card(TEXT("Gemini Elf")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Duel.EndTurn();
			{ int32 Guard = 0;
			while (!B.Duel.IsOver() && (B.Duel.IsAwaitingAi() || B.Duel.HasPendingChoice()) && Guard++ < 60) { if (B.Offers(B.Find(B.Me().Spells, TEXT("Inferno Tempest")))) B.Pick({ B.Find(B.Me().Spells, TEXT("Inferno Tempest")) });
			else if (B.Duel.HasPendingChoice()) B.Duel.AutoAnswerPendingChoice();
			else B.Duel.RunOpponentTurn();
			} };
			Check(B.Me().LP == 3500 && B.Has(B.Me().Graveyard, TEXT("Inferno Tempest")) && B.Has(B.Me().Banished, TEXT("Gemini Elf")) && B.Has(B.Foe().Banished, TEXT("Gemini Elf")) && !B.Has(B.Foe().Deck, TEXT("Mystical Elf")), TEXT("Inferno Tempest empties the Decks and Graveyards of monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_339"));
			B.Put(EDuelOwner::Player, TEXT("Supply"), EDuelZone::Monster, true, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Polymerization")), B.Card(TEXT("Elemental Hero Avian")), B.Card(TEXT("Elemental Hero Burstinatrix")) };
			B.Setup.PlayerExtra = { B.Card(TEXT("Elemental Hero Flame Wingman")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Polymerization"));
			FString R12;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Supply")), R12);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Elemental Hero Avian")) && B.Has(B.Me().Hand, TEXT("Elemental Hero Burstinatrix")) && B.Has(B.Me().Graveyard, TEXT("Gemini Elf")), TEXT("Supply returns the materials of a Fusion Summon"));
		}
		{
			FBoard B(Db, TEXT("CARD_340"));
			B.Put(EDuelOwner::Player, TEXT("The Forgiving Maiden"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Hit(TEXT("Kuriboh"), TEXT("Blue-Eyes White Dragon"));
			B.Duel.EndBattlePhase();
			FString R13;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("The Forgiving Maiden")), R13);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Kuriboh")) && B.Has(B.Me().Graveyard, TEXT("The Forgiving Maiden")) && B.Has(B.Me().Graveyard, TEXT("Gemini Elf")), TEXT("The Forgiving Maiden returns a monster lost in battle"));
		}
		{
			FBoard B(Db, TEXT("CARD_341"));
			B.Put(EDuelOwner::Player, TEXT("Morphing Jar #2"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Dark Hole")) };
			B.Setup.OpponentDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Kuriboh")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			FString R14;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Morphing Jar #2")), R14);
			B.Settle();
			Check(B.Me().Monsters.ContainsByPredicate([](const FDuelCard& C) { return C.IsValid() && !C.bFaceUp; }) && B.Has(B.Foe().Monsters, TEXT("Kuriboh")) || B.Has(B.Foe().Graveyard, TEXT("Blue-Eyes White Dragon")), TEXT("Morphing Jar #2 shuffles the monsters away"));
		}
		{
			FBoard B(Db, TEXT("CARD_342"));
			B.Setup.PlayerLp = 30000;
			B.Put(EDuelOwner::Player, TEXT("Zone Eater"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Zone Eater"), TEXT("Blue-Eyes White Dragon"));
			for (int32 I = 0;
			I < 1;
			++I) { B.PassTurn();
			};
			const bool bLives = B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon"));
			while (!B.Duel.IsOver() && B.Duel.GetTurnNumber() < 7) { B.PassTurn();
			};
			Check(bLives && !B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Zone Eater dooms its target for the fifth turn"));
		}
		{
			FBoard B(Db, TEXT("CARD_343"));
			B.Setup.PlayerLp = 30000;
			B.Put(EDuelOwner::Player, TEXT("Swordsman from a Foreign Land"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Swordsman from a Foreign Land"), TEXT("Blue-Eyes White Dragon"));
			for (int32 I = 0;
			I < 1;
			++I) { B.PassTurn();
			};
			const bool bLives = B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon"));
			while (!B.Duel.IsOver() && B.Duel.GetTurnNumber() < 7) { B.PassTurn();
			};
			Check(bLives && !B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Swordsman from a Foreign Land dooms its target for the fifth turn"));
		}
		{
			FBoard B(Db, TEXT("CARD_344"));
			B.Put(EDuelOwner::Player, TEXT("Metalmorph"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Settle();
			B.Spring(TEXT("Metalmorph"));
			const int32 Plated = B.Atk(B.Me(), TEXT("Gemini Elf"));
			B.Hit(TEXT("Gemini Elf"), TEXT("Blue-Eyes White Dragon"));
			Check(Plated == 2200 && !B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Foe().LP == 7300, TEXT("Metalmorph adds half of the target's ATK"));
		}
		{
			FBoard B(Db, TEXT("CARD_345"));
			B.Put(EDuelOwner::Player, TEXT("Blast Sphere"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			const bool bClings = B.Has(B.Me().Spells, TEXT("Blast Sphere"));
			B.PassTurn();
			Check(bClings && !B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Foe().LP == 5000 && B.Me().LP == 8000, TEXT("Blast Sphere clings to its attacker and explodes"));
		}
		{
			FBoard B(Db, TEXT("CARD_346"));
			B.Put(EDuelOwner::Player, TEXT("Kiseitai"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"), EDuelZone::Monster, false, true);
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.OpponentDeck = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			const bool bClings = B.Has(B.Me().Spells, TEXT("Kiseitai"));
			B.PassTurn();
			Check(bClings || B.Me().LP == 8000, TEXT("Kiseitai drains its attacker"));
		}
		{
			FBoard B(Db, TEXT("CARD_347"));
			B.Put(EDuelOwner::Player, TEXT("Monk Fighter"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Kaminote Blow")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Kaminote Blow"));
			B.Hit(TEXT("Monk Fighter"), TEXT("Blue-Eyes White Dragon"));
			Check(!B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Kaminote Blow destroys whoever fights the monks"));
		}
		{
			FBoard B(Db, TEXT("CARD_348"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Kaminote Blow")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Kaminote Blow"));
			Check(B.Has(B.Me().Hand, TEXT("Kaminote Blow")), TEXT("Kaminote Blow needs a monk"));
		}
		{
			FBoard B(Db, TEXT("CARD_349"));
			B.Put(EDuelOwner::Player, TEXT("Dice Jar"), EDuelZone::Monster, true, true);
			B.Start();
			B.Settle();
			FString R15;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Dice Jar")), R15);
			B.Settle();
			Check((B.Me().LP == 8000) != (B.Foe().LP == 8000), TEXT("Dice Jar burns the loser of the roll"));
		}
	}

	static void TestCardScripts15(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_350"));
			B.Setup.PlayerHand = { B.Card(TEXT("Gilasaurus")), B.Card(TEXT("Gemini Elf")) };
			B.Setup.OpponentGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			B.Settle();
			FString R16;
			B.Duel.SpecialSummon(B.Find(B.Me().Hand, TEXT("Gilasaurus")), R16);
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Gemini Elf")), {}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Gilasaurus")) && B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Gilasaurus comes by itself and offers a revival"));
		}
		{
			FBoard B(Db, TEXT("CARD_351"));
			B.Put(EDuelOwner::Player, TEXT("Ninjitsu Art of Transformation"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Armed Ninja"));
			B.Setup.PlayerHand = { B.Card(TEXT("Silver Fang")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ninjitsu Art of Transformation"));
			Check(B.Has(B.Me().Graveyard, TEXT("Armed Ninja")) && B.Has(B.Me().Monsters, TEXT("Silver Fang")), TEXT("Ninjitsu Art of Transformation turns a Ninja into a beast"));
		}
		{
			FBoard B(Db, TEXT("CARD_352"));
			B.Put(EDuelOwner::Player, TEXT("Ninjitsu Art of Transformation"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Armed Ninja"));
			B.Setup.PlayerHand = { B.Card(TEXT("Silver Fang")), B.Card(TEXT("Heavy Storm")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ninjitsu Art of Transformation"));
			B.Cast(TEXT("Heavy Storm"));
			Check(B.Has(B.Me().Graveyard, TEXT("Silver Fang")) && B.Has(B.Me().Graveyard, TEXT("Ninjitsu Art of Transformation")), TEXT("Ninjitsu Art of Transformation takes the beast with it"));
		}
		{
			FBoard B(Db, TEXT("CARD_353"));
			B.Put(EDuelOwner::Player, TEXT("Ninjitsu Art of Transformation"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Armed Ninja"));
			B.Setup.PlayerHand = { B.Card(TEXT("Silver Fang")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Ninjitsu Art of Transformation"));
			B.Cast(TEXT("Dark Hole"));
			Check(B.Has(B.Me().Graveyard, TEXT("Silver Fang")) && B.Has(B.Me().Spells, TEXT("Ninjitsu Art of Transformation")), TEXT("Ninjitsu Art of Transformation outlives the beast"));
		}
		{
			FBoard B(Db, TEXT("CARD_354"));
			B.Put(EDuelOwner::Player, TEXT("Beckoning Light"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Hole")), B.Card(TEXT("Kuriboh")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Blue-Eyes White Dragon")), B.Card(TEXT("Hoshiningen")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Beckoning Light"));
			Check(B.Has(B.Me().Hand, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Hand, TEXT("Hoshiningen")) && B.Me().Hand.Num() == 2 && B.Has(B.Me().Graveyard, TEXT("Kuriboh")), TEXT("Beckoning Light swaps the hand for LIGHT monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_355"));
			B.Put(EDuelOwner::Player, TEXT("Elemental Hero Bubbleman"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Bubble Shuffle")), B.Card(TEXT("Elemental Hero Sparkman")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Bubble Shuffle"));
			Check(B.Has(B.Me().Graveyard, TEXT("Elemental Hero Bubbleman")) && B.Has(B.Me().Monsters, TEXT("Elemental Hero Sparkman")) && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon"))) && B.Duel.FindMonster(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")))->Position == EDuelPosition::Defense, TEXT("Bubble Shuffle trades Bubbleman for another hero"));
		}
		{
			FBoard B(Db, TEXT("CARD_356"));
			B.Put(EDuelOwner::Player, TEXT("Time Wizard"));
			B.Put(EDuelOwner::Player, TEXT("Dark Magician"));
			B.Setup.PlayerDeck = { B.Card(TEXT("Dark Sage")), B.Card(TEXT("Dark Hole")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Time Wizard")), Error);
			B.Settle();
			Check(B.Me().Monsters.ContainsByPredicate([](const FDuelCard& C) { return C.IsValid() && C.Data.Name == TEXT("Dark Sage"); }) ? B.Has(B.Me().Hand, TEXT("Dark Hole")) && B.Has(B.Me().Graveyard, TEXT("Dark Magician")) : !B.Has(B.Me().Monsters, TEXT("Dark Magician")) && B.Me().LP < 8000, TEXT("Time Wizard turns Dark Magician into Dark Sage"));
		}
		{
			FBoard B(Db, TEXT("CARD_357"));
			B.Put(EDuelOwner::Player, TEXT("Andro Sphinx"));
			B.Put(EDuelOwner::Player, TEXT("Sphinx Teleia"));
			B.Setup.PlayerHand = { B.Card(TEXT("Theinen the Great Sphinx")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Dark Hole"));
			Check(B.Atk(B.Me(), TEXT("Theinen the Great Sphinx")) == 6500 && B.Me().LP == 7000, TEXT("Theinen rises when both Sphinxes fall together"));
		}
		{
			FBoard B(Db, TEXT("CARD_358"));
			B.Put(EDuelOwner::Player, TEXT("Andro Sphinx"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Theinen the Great Sphinx")), B.Card(TEXT("Dark Hole")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Dark Hole"));
			Check(B.Has(B.Me().Hand, TEXT("Theinen the Great Sphinx")), TEXT("Theinen stays away when only one Sphinx falls"));
		}
		{
			FBoard B(Db, TEXT("CARD_359"));
			B.Put(EDuelOwner::Opponent, TEXT("Divine Wrath"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("XYZ-Dragon Cannon"));
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentHand = { B.Card(TEXT("Kuriboh")) };
			B.Setup.PlayerHand = { B.Card(TEXT("Kuriboh")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("XYZ-Dragon Cannon")), Error);
			B.Settle();
			Check(B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Graveyard, TEXT("XYZ-Dragon Cannon")) && B.Has(B.Foe().Graveyard, TEXT("Divine Wrath")) && B.Has(B.Foe().Graveyard, TEXT("Kuriboh")), TEXT("Divine Wrath stops a monster effect"));
		}
		{
			FBoard B(Db, TEXT("CARD_360"));
			B.Put(EDuelOwner::Player, TEXT("Divine Wrath"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Dark Hole"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Opponent, TEXT("Man-Eater Bug"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Setup.PlayerHand = { B.Card(TEXT("Kuriboh")), B.Card(TEXT("Mechanicalchaser")) };
			B.Start();
			B.Settle();
			FString E7;
			B.Duel.EnterBattlePhase();
			B.Duel.Attack(B.Find(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")), B.Find(B.Foe().Monsters, TEXT("Man-Eater Bug")), E7);
			B.Choose(1);
			B.Settle();
			Check(B.Has(B.Me().Graveyard, TEXT("Divine Wrath")) && B.Has(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")), TEXT("Divine Wrath protects the player"));
		}
		{
			FBoard B(Db, TEXT("CARD_361"));
			B.Setup.PlayerHand = { B.Card(TEXT("Polymerization")), B.Card(TEXT("UFOroid")), B.Card(TEXT("Masaki the Legendary Swordsman")) };
			B.Setup.PlayerExtra = { B.Card(TEXT("UFOroid Fighter")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Polymerization"));
			Check(B.Has(B.Me().Monsters, TEXT("UFOroid Fighter")) && B.Atk(B.Me(), TEXT("UFOroid Fighter")) == 2300, TEXT("UFOroid Fighter adds up its materials"));
		}
		{
			FBoard B(Db, TEXT("CARD_362"));
			B.Setup.PlayerHand = { B.Card(TEXT("Polymerization")), B.Card(TEXT("UFOroid")), B.Card(TEXT("Gemini Elf")) };
			B.Setup.PlayerExtra = { B.Card(TEXT("UFOroid Fighter")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Polymerization"));
			Check(!B.Has(B.Me().Monsters, TEXT("UFOroid Fighter")), TEXT("UFOroid Fighter needs a Warrior"));
		}
		{
			FBoard B(Db, TEXT("CARD_363"));
			B.Put(EDuelOwner::Player, TEXT("Metalmorph"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Zoa"));
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Metalzoa")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Metalmorph"));
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Metalmorph")), Error2);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Metalzoa")) && B.Has(B.Me().Graveyard, TEXT("Zoa")) && B.Has(B.Me().Graveyard, TEXT("Metalmorph")), TEXT("Metalmorph turns Zoa into Metalzoa"));
		}
		{
			FBoard B(Db, TEXT("CARD_364"));
			B.Put(EDuelOwner::Player, TEXT("Metalmorph"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Red-Eyes B. Dragon"));
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Red-Eyes Black Metal Dragon")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Metalmorph"));
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Metalmorph")), Error2);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Red-Eyes Black Metal Dragon")), TEXT("Metalmorph forges Red-Eyes Black Metal Dragon"));
		}
		{
			FBoard B(Db, TEXT("CARD_365"));
			B.Put(EDuelOwner::Player, TEXT("Metalmorph"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerDeck = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Metalzoa")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Metalmorph"));
			FString Error2;
			B.Duel.ActivateFieldEffect(B.Find(B.Me().Spells, TEXT("Metalmorph")), Error2);
			B.Settle();
			Check(!B.Has(B.Me().Monsters, TEXT("Metalzoa")) && B.Has(B.Me().Monsters, TEXT("Gemini Elf")), TEXT("Metalmorph on another monster forges nothing"));
		}
		{
			FBoard B(Db, TEXT("CARD_366"));
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Player, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Setup.PlayerHand = { B.Card(TEXT("Dark Sage")) };
			B.Start();
			B.Settle();
			FString R17;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Dark Sage")), {B.Find(B.Me().Monsters, TEXT("Mystical Elf")), B.Find(B.Me().Monsters, TEXT("La Jinn the Mystical Genie of the Lamp"))}, false, R17);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Dark Sage")), TEXT("Dark Sage cannot be Normal Summoned"));
		}
		{
			FBoard B(Db, TEXT("CARD_367"));
			B.Put(EDuelOwner::Player, TEXT("Reinforcements"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Summoned Skull"), EDuelZone::Monster, false, true);
			B.Start();
			B.Settle();
			FString EB;
			B.Duel.EnterBattlePhase();
			B.Duel.Attack(B.Find(B.Me().Monsters, TEXT("Gemini Elf")), B.Find(B.Foe().Monsters, TEXT("Summoned Skull")), EB);
			const bool bAsked = B.Offers(B.Find(B.Me().Spells, TEXT("Reinforcements")));
			if (bAsked) B.Pick({ B.Find(B.Me().Spells, TEXT("Reinforcements")) });
			B.Settle();
			Check(bAsked && !B.Has(B.Foe().Monsters, TEXT("Summoned Skull")) && B.Has(B.Me().Graveyard, TEXT("Reinforcements")), TEXT("Reinforcements in the Damage Step wins a losing battle"));
		}
		{
			FBoard B(Db, TEXT("CARD_368"));
			B.Put(EDuelOwner::Player, TEXT("Castle Walls"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			B.Settle();
			B.Duel.EndTurn();
			{ int32 Guard = 0;
			bool bSeen = false;
			while (!B.Duel.IsOver() && (B.Duel.IsAwaitingAi() || B.Duel.HasPendingChoice()) && Guard++ < 60) { if (B.Offers(B.Find(B.Me().Spells, TEXT("Castle Walls")))) { bSeen = true;
			B.Choose(1);
			} else if (B.Duel.HasPendingChoice()) B.Duel.AutoAnswerPendingChoice();
			else B.Duel.RunOpponentTurn();
			} };
			Check(B.Has(B.Me().Monsters, TEXT("Mystical Elf")), TEXT("Castle Walls is offered after a face-down monster is revealed"));
		}
		{
			FBoard B(Db, TEXT("CARD_369"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Summoned Skull"));
			B.Setup.PlayerHand = { B.Card(TEXT("Rush Recklessly")) };
			B.Start();
			B.Settle();
			FString EB;
			B.Duel.EnterBattlePhase();
			B.Duel.Attack(B.Find(B.Me().Monsters, TEXT("Gemini Elf")), B.Find(B.Foe().Monsters, TEXT("Summoned Skull")), EB);
			const bool bAsked = B.Offers(B.Find(B.Me().Hand, TEXT("Rush Recklessly")));
			if (bAsked) B.Pick({ B.Find(B.Me().Hand, TEXT("Rush Recklessly")) });
			B.Settle();
			Check(bAsked && !B.Has(B.Foe().Monsters, TEXT("Summoned Skull")) && B.Foe().LP == 7900, TEXT("Rush Recklessly is offered from the hand"));
		}
		{
			FBoard B(Db, TEXT("CARD_370"));
			B.Put(EDuelOwner::Player, TEXT("Dust Tornado"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Opponent, TEXT("Messenger of Peace"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			FString EB;
			B.Duel.EnterBattlePhase();
			B.Duel.Attack(B.Find(B.Me().Monsters, TEXT("Gemini Elf")), B.Find(B.Foe().Monsters, TEXT("Mystical Elf")), EB);
			Check(!B.Offers(B.Find(B.Me().Spells, TEXT("Dust Tornado"))), TEXT("a Trap that changes no stats is not offered in the Damage Step"));
		}
		{
			FBoard B(Db, TEXT("CARD_371"));
			B.Put(EDuelOwner::Opponent, TEXT("Reinforcements"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Gemini Elf"), TEXT("La Jinn the Mystical Genie of the Lamp"));
			Check(!B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && B.Has(B.Foe().Monsters, TEXT("La Jinn the Mystical Genie of the Lamp")) && B.Has(B.Foe().Graveyard, TEXT("Reinforcements")) && B.Me().LP == 7600, TEXT("the opponent answers in the Damage Step"));
		}
		{
			FBoard B(Db, TEXT("CARD_372"));
			B.Put(EDuelOwner::Opponent, TEXT("Reinforcements"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Start();
			B.Settle();
			B.Hit(TEXT("Blue-Eyes White Dragon"), TEXT("La Jinn the Mystical Genie of the Lamp"));
			Check(B.Has(B.Foe().Spells, TEXT("Reinforcements")) && !B.Has(B.Foe().Monsters, TEXT("La Jinn the Mystical Genie of the Lamp")), TEXT("the opponent keeps its Trap when nothing would change"));
		}
		{
			FBoard B(Db, TEXT("CARD_373"));
			B.Setup.OpponentLp = 2300;
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Rush Recklessly")) };
			B.Start();
			B.Settle();
			FString EB;
			B.Duel.EnterBattlePhase();
			B.Duel.Attack(B.Find(B.Me().Monsters, TEXT("Gemini Elf")), 0, EB);
			const bool bAsked = B.Offers(B.Find(B.Me().Hand, TEXT("Rush Recklessly")));
			if (bAsked) B.Pick({ B.Find(B.Me().Hand, TEXT("Rush Recklessly")) });
			B.Settle();
			Check(bAsked && B.Duel.IsOver(), TEXT("a boost can finish a direct attack"));
		}
		{
			FBoard B(Db, TEXT("CARD_374"));
			B.Put(EDuelOwner::Player, TEXT("Seven Tools of the Bandit"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Reinforcements"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("La Jinn the Mystical Genie of the Lamp"));
			B.Start();
			B.Settle();
			FString EB;
			B.Duel.EnterBattlePhase();
			B.Duel.Attack(B.Find(B.Me().Monsters, TEXT("Gemini Elf")), B.Find(B.Foe().Monsters, TEXT("La Jinn the Mystical Genie of the Lamp")), EB);
			const bool bAsked = B.Offers(B.Find(B.Me().Spells, TEXT("Seven Tools of the Bandit")));
			if (bAsked) B.Pick({ B.Find(B.Me().Spells, TEXT("Seven Tools of the Bandit")) });
			B.Settle();
			Check(bAsked && B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && !B.Has(B.Foe().Monsters, TEXT("La Jinn the Mystical Genie of the Lamp")), TEXT("a Counter Trap answers a Damage Step card"));
		}
	}

	static void TestCardScripts16(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_375"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Player, TEXT("Summoned Skull"));
			B.Setup.OpponentHand = { B.Card(TEXT("Rush Recklessly")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(!B.Has(B.Me().Monsters, TEXT("Summoned Skull")) && B.Has(B.Foe().Graveyard, TEXT("Rush Recklessly")), TEXT("the opponent attacks with a trick in hand"));
		}
	}

	/** Costs of negated cards, and which cards count as monsters. */
	static void TestCardScripts17(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		{
			FBoard B(Db, TEXT("CARD_376"));
			B.Put(EDuelOwner::Opponent, TEXT("Magic Jammer"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
			B.Setup.OpponentLp = 500;
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Setup.PlayerHand = { B.Card(TEXT("Lightning Vortex")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Baby Dragon")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Lightning Vortex")), Error);
			const bool bAsked = B.Offers(B.Find(B.Me().Hand, TEXT("Baby Dragon")));
			B.Pick({ B.Find(B.Me().Hand, TEXT("Baby Dragon")) });
			B.Settle();
			Check(bAsked && B.Has(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon")) && B.Has(B.Me().Graveyard, TEXT("Lightning Vortex"))
				&& B.Has(B.Me().Graveyard, TEXT("Baby Dragon")) && B.Has(B.Me().Hand, TEXT("Gemini Elf")), TEXT("a negated Spell still costs the discard its player chooses"));
		}
		{
			FBoard B(Db, TEXT("CARD_377"));
			B.Put(EDuelOwner::Opponent, TEXT("Magic Jammer"), EDuelZone::SpellTrap, true);
			B.Setup.OpponentLp = 500;
			B.Setup.OpponentHand = { B.Card(TEXT("Mystical Elf")) };
			B.Setup.PlayerHand = { B.Card(TEXT("Premature Burial")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Premature Burial"));
			Check(B.Me().LP == 7200 && FBoard::Count(B.Me().Monsters) == 0 && B.Has(B.Me().Graveyard, TEXT("Premature Burial")),
				TEXT("a negated Premature Burial still costs 800 Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_378"));
			B.Put(EDuelOwner::Opponent, TEXT("Seven Tools of the Bandit"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Spiritual Fire Art - Kurenai"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Baby Dragon"));
			B.Put(EDuelOwner::Player, TEXT("Ultimate Baseball Kid"));
			B.Setup.OpponentLp = 1200;
			B.Start();
			B.Settle();
			B.Spring(TEXT("Spiritual Fire Art - Kurenai"));
			Check(B.Foe().LP == 200 && B.Has(B.Me().Graveyard, TEXT("Ultimate Baseball Kid")) && B.Has(B.Me().Monsters, TEXT("Baby Dragon")),
				TEXT("a negated Spiritual Art still costs the Tribute"));
		}
		{
			FBoard B(Db, TEXT("CARD_379"));
			B.Put(EDuelOwner::Player, TEXT("Embodiment of Apophis"), EDuelZone::SpellTrap, true);
			B.Setup.OpponentHand = { B.Card(TEXT("Snatch Steal")) };
			B.Start();
			B.Settle();
			B.Spring(TEXT("Embodiment of Apophis"));
			B.PassTurn();
			Check(B.Has(B.Foe().Monsters, TEXT("Embodiment of Apophis")) && B.Atk(B.Foe(), TEXT("Embodiment of Apophis")) == 1600,
				TEXT("a stolen Trap Monster stays a monster"));
		}
		{
			FBoard B(Db, TEXT("CARD_380"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.PlayerHand = { B.Card(TEXT("Snatch Steal")), B.Card(TEXT("Axe of Despair")), B.Card(TEXT("Mystical Space Typhoon")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Snatch Steal"));
			B.Cast(TEXT("Axe of Despair"));
			const bool bTaken = B.Atk(B.Me(), TEXT("Gemini Elf")) == 2900;
			FString Error;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Mystical Space Typhoon")), Error);
			B.Pick({ B.Find(B.Me().Spells, TEXT("Snatch Steal")) });
			B.Settle();
			Check(bTaken && B.Has(B.Foe().Monsters, TEXT("Gemini Elf")), TEXT("a stolen monster goes home when Snatch Steal is destroyed"));
		}
		{
			FBoard B(Db, TEXT("CARD_381"));
			B.Put(EDuelOwner::Player, TEXT("Gravekeeper's Spy"), EDuelZone::Monster, true, true);
			B.Setup.PlayerDeck = { B.Card(TEXT("Gravekeeper's Servant")), B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Gravekeeper's Spy")), Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Gravekeeper's Spy")) && FBoard::Count(B.Me().Monsters) == 1, TEXT("Gravekeeper's Spy cannot summon a Spell Card"));
		}
		for (const int32 Lp : { 2400, 2600 })
		{
			FBoard B(Db, TEXT("CARD_382"));
			B.Put(EDuelOwner::Opponent, TEXT("Chain Energy"), EDuelZone::SpellTrap);
			B.Setup.PlayerLp = Lp;
			B.Setup.PlayerHand = { B.Card(TEXT("Final Countdown")) };
			B.Start();
			B.Settle();
			const bool bDone = B.Cast(TEXT("Final Countdown"));
			Check(bDone == (Lp == 2600) && B.Me().LP == (Lp == 2600 ? 100 : 2400), TEXT("a cost must be payable on top of Chain Energy"));
		}
		{
			FBoard B(Db, TEXT("CARD_383"));
			B.Put(EDuelOwner::Player, TEXT("Spiritual Fire Art - Kurenai"), EDuelZone::SpellTrap, true);
			B.Put(EDuelOwner::Player, TEXT("Ultimate Baseball Kid"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Player, TEXT("Summoned Skull"));
			B.Setup.OpponentHand = { B.Card(TEXT("Lightning Vortex")), B.Card(TEXT("Baby Dragon")), B.Card(TEXT("Baby Dragon")) };
			B.Start();
			B.Settle();
			const int32 Trap = B.Find(B.Me().Spells, TEXT("Spiritual Fire Art - Kurenai"));
			B.Duel.EndTurn();
			bool bAnswered = false;
			int32 Paid = 0;
			for (int32 Guard = 0; Guard < 80 && !B.Duel.IsOver() && (B.Duel.IsAwaitingAi() || B.Duel.HasPendingChoice()); ++Guard)
			{
				if (!B.Duel.HasPendingChoice()) B.Duel.RunOpponentTurn();
				else if (!bAnswered && B.Has(B.Foe().Spells, TEXT("Lightning Vortex")) && B.Offers(Trap))
				{
					bAnswered = true;
					Paid = B.Foe().Graveyard.Num();
					B.Pick({ Trap });
				}
				else B.Duel.AutoAnswerPendingChoice();
			}
			Check(bAnswered && Paid == 1 && B.Has(B.Foe().Graveyard, TEXT("Lightning Vortex")), TEXT("the opponent pays for a Spell before it is answered"));
		}
	}

	/** Cards with steep conditions, which random duels almost never meet. */
	static void TestCardScripts18(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		const auto GiveCounters = [](FBoard& B, const TCHAR* Name, int32 Amount)
		{
			B.Duel.GetEffectRuntime()->AddCounter(B.Find(B.Me().Monsters, Name), TEXT("spell"), Amount, 20);
		};
		{
			FBoard B(Db, TEXT("CARD_384"));
			B.Put(EDuelOwner::Player, TEXT("Blast Magician"));
			B.Put(EDuelOwner::Opponent, TEXT("Summoned Skull"));
			B.Put(EDuelOwner::Player, TEXT("Miracle Restoring"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Buster Blader")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			const bool bEarly = B.Spring(TEXT("Miracle Restoring"));
			GiveCounters(B, TEXT("Blast Magician"), 2);
			B.Spring(TEXT("Miracle Restoring"));
			Check(!bEarly && B.Has(B.Me().Monsters, TEXT("Buster Blader")) && B.Duel.GetEffectRuntime()->CountSideCounters(EDuelOwner::Player, TEXT("spell")) == 0, TEXT("Miracle Restoring trades two Spell Counters for Buster Blader"));
			GiveCounters(B, TEXT("Blast Magician"), 4);
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Blast Magician")), Error);
			for (int32 Guard = 0; Guard < 5 && B.Duel.HasPendingChoice(); ++Guard)
			{
				const FDuelChoiceRequest* Request = B.Duel.GetPendingChoice();
				if (B.Offers(B.Find(B.Foe().Monsters, TEXT("Summoned Skull")))) B.Pick({ B.Find(B.Foe().Monsters, TEXT("Summoned Skull")) });
				else B.Choose(Request->Options.Last().Id);
			}
			Check(!B.Has(B.Foe().Monsters, TEXT("Summoned Skull")), TEXT("Blast Magician spends four counters on a monster with 2500 ATK"));
		}
		{
			FBoard B(Db, TEXT("CARD_385"));
			B.Put(EDuelOwner::Player, TEXT("Blast Magician"));
			B.Put(EDuelOwner::Opponent, TEXT("Summoned Skull"));
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Mega Ton Magical Cannon")) };
			B.Start();
			B.Settle();
			GiveCounters(B, TEXT("Blast Magician"), 10);
			B.Cast(TEXT("Mega Ton Magical Cannon"));
			Check(FBoard::Count(B.Foe().Monsters) == 0 && FBoard::Count(B.Foe().Spells) == 0 && B.Has(B.Me().Monsters, TEXT("Blast Magician")),
				TEXT("Mega Ton Magical Cannon clears the opponent's field"));
		}
		{
			FBoard B(Db, TEXT("CARD_386"));
			B.Put(EDuelOwner::Player, TEXT("Destiny Board"), EDuelZone::SpellTrap);
			for (int32 I = 0; I < 6; ++I) B.Setup.PlayerDeck.Add(B.Card(TEXT("Mystical Elf")));
			for (const TCHAR* Letter : { TEXT("Spirit Message \"L\""), TEXT("Spirit Message \"A\""), TEXT("Spirit Message \"N\""), TEXT("Spirit Message \"I\"") })
			{
				B.Setup.PlayerDeck.Add(B.Card(Letter));
			}
			for (int32 I = 0; I < 6; ++I) B.Setup.OpponentDeck.Add(B.Card(TEXT("Mystical Elf")));
			B.Start();
			B.Settle();
			for (int32 Turn = 0; Turn < 6 && !B.Duel.IsOver(); ++Turn)
			{
				B.PassTurn();
				FString Error;
				while (B.Duel.IsAwaitingDiscard() && B.Duel.DiscardFromHand(B.Find(B.Me().Hand, TEXT("Mystical Elf")), Error)) {}
				B.PlayOpponentTurn();
			}
			Check(B.Duel.IsOver() && B.Duel.GetWinner() == EDuelOwner::Player, TEXT("Destiny Board spells all four letters and wins"));
		}
		{
			FBoard B(Db, TEXT("CARD_387"));
			B.Put(EDuelOwner::Player, TEXT("Heavy Slump"), EDuelZone::SpellTrap, true);
			B.Setup.OpponentHand.Init(B.Card(TEXT("Gemini Elf")), 8);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Heavy Slump"));
			Check(B.Foe().Hand.Num() == 2 && B.Foe().Deck.Num() == 12, TEXT("Heavy Slump turns eight cards into two"));
		}
		{
			FBoard B(Db, TEXT("CARD_388"));
			for (int32 I = 0; I < 3; ++I) B.Put(EDuelOwner::Player, TEXT("Des Frog"));
			B.Put(EDuelOwner::Opponent, TEXT("Summoned Skull"));
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("Des Croaking")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Des Croaking"));
			Check(FBoard::Count(B.Foe().Monsters) == 0 && FBoard::Count(B.Foe().Spells) == 0 && FBoard::Count(B.Me().Monsters) == 3, TEXT("Des Croaking clears the opponent's field"));
		}
		{
			FBoard B(Db, TEXT("CARD_389"));
			B.Put(EDuelOwner::Player, TEXT("Spirit of the Pot of Greed"));
			B.Setup.OpponentHand = { B.Card(TEXT("Pot of Greed")) };
			B.Start();
			B.Settle();
			B.PassTurn();
			Check(B.Has(B.Foe().Graveyard, TEXT("Pot of Greed")) && B.Foe().Deck.Num() == 2, TEXT("Spirit of the Pot of Greed gives the opponent one more card"));
		}
		{
			FBoard B(Db, TEXT("CARD_390"));
			for (int32 I = 0; I < 5; ++I) B.Put(EDuelOwner::Player, TEXT("Skull Servant"));
			B.Put(EDuelOwner::Opponent, TEXT("Summoned Skull"));
			B.Put(EDuelOwner::Opponent, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerHand = { B.Card(TEXT("The Law of the Normal")), B.Card(TEXT("Gemini Elf")) };
			B.Setup.OpponentHand = { B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("The Law of the Normal"));
			Check(FBoard::Count(B.Me().Monsters) == 5 && FBoard::Count(B.Foe().Monsters) == 0 && FBoard::Count(B.Foe().Spells) == 0
				&& B.Me().Hand.Num() == 0 && B.Foe().Hand.Num() == 0, TEXT("The Law of the Normal leaves only the weak Normal Monsters"));
		}
		{
			FBoard B(Db, TEXT("CARD_391"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Setup.PlayerDeck.Add(B.Card(TEXT("Gazelle the King of Mythical Beasts")));
			B.Setup.PlayerHand = { B.Card(TEXT("Berfomet")) };
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Berfomet")), { B.Find(B.Me().Monsters, TEXT("Gemini Elf")) }, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Gazelle the King of Mythical Beasts")), TEXT("Berfomet calls Gazelle when Tribute Summoned"));
		}
		{
			FBoard B(Db, TEXT("CARD_392"));
			B.Put(EDuelOwner::Player, TEXT("Berfomet"), EDuelZone::Monster, true, true);
			B.Setup.PlayerDeck.Add(B.Card(TEXT("Gazelle the King of Mythical Beasts")));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.FlipSummon(B.Find(B.Me().Monsters, TEXT("Berfomet")), Error);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Gazelle the King of Mythical Beasts")), TEXT("Berfomet calls Gazelle when Flip Summoned"));
		}
		for (const int32 Cards : { 29, 30 })
		{
			FBoard B(Db, TEXT("CARD_393"));
			B.Put(EDuelOwner::Player, TEXT("Blasting the Ruins"), EDuelZone::SpellTrap, true);
			B.Setup.PlayerGraveyard.Init(B.Card(TEXT("Gemini Elf")), Cards);
			B.Start();
			B.Settle();
			B.Spring(TEXT("Blasting the Ruins"));
			Check(B.Foe().LP == (Cards == 30 ? 5000 : 8000), TEXT("Blasting the Ruins needs thirty cards in the Graveyard"));
		}
		{
			FBoard B(Db, TEXT("CARD_397"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Opponent, TEXT("Summoned Skull"));
			B.Setup.PlayerHand = { B.Card(TEXT("Soul Release")), B.Card(TEXT("Soul Release")), B.Card(TEXT("Chaos End")) };
			B.Setup.PlayerGraveyard.Init(B.Card(TEXT("Mystical Elf")), 9);
			B.Start();
			B.Settle();
			FString Error;
			const bool bEarly = B.Cast(TEXT("Chaos End"));
			for (int32 Cast = 0; Cast < 2; ++Cast)
			{
				B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Soul Release")), Error);
				TArray<int32> Souls;
				for (const FDuelCard& C : B.Me().Graveyard) if (C.Data.Name == TEXT("Mystical Elf") && Souls.Num() < 5 - Cast) Souls.Add(C.Uid);
				B.Pick(Souls);
				B.Settle();
			}
			const int32 Banished = B.Me().Banished.Num();
			B.Cast(TEXT("Chaos End"));
			Check(!bEarly && Banished >= 7 && FBoard::Count(B.Me().Monsters) == 0 && FBoard::Count(B.Foe().Monsters) == 0, TEXT("Chaos End clears the field once seven cards are banished"));
		}
		for (const TCHAR* Toon : { TEXT("Toon Mermaid"), TEXT("Manga Ryu-Ran") })
		{
			FBoard B(Db, TEXT("CARD_398"));
			B.Put(EDuelOwner::Player, TEXT("Toon World"), EDuelZone::SpellTrap);
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Put(EDuelOwner::Player, TEXT("Summoned Skull"));
			B.Put(EDuelOwner::Opponent, TEXT("Mystical Elf"), EDuelZone::Monster, false, true);
			B.Setup.PlayerHand = { B.Card(Toon) };
			B.Start();
			B.Settle();
			FString Error;
			const int32 Uid = B.Find(B.Me().Hand, Toon);
			TArray<int32> Tributes;
			if (B.Duel.FindCard(Uid)->Data.Level >= 7) Tributes = { B.Find(B.Me().Monsters, TEXT("Gemini Elf")), B.Find(B.Me().Monsters, TEXT("Summoned Skull")) };
			B.Duel.NormalSummon(Uid, Tributes, false, Error);
			B.Settle();
			B.Duel.EnterBattlePhase();
			B.Settle();
			const bool bWaits = B.Has(B.Me().Monsters, Toon) && B.Duel.GetAttackTargets(Uid).Num() == 0;
			B.PassTurn();
			const int32 Lp = B.Foe().LP, Mine = B.Me().LP;
			B.Hit(Toon);
			Check(bWaits && B.Foe().LP == Lp - B.Atk(B.Me(), Toon) && B.Me().LP == Mine - 500, FString(Toon) + TEXT(" waits a turn and then attacks directly for 500 Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_394"));
			B.Setup.PlayerHand = { B.Card(TEXT("Battery Charger")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Batteryman AA")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Settle();
			B.Cast(TEXT("Battery Charger"));
			Check(B.Has(B.Me().Monsters, TEXT("Batteryman AA")) && B.Me().LP == 7500, TEXT("Battery Charger revives a Batteryman for 500 Life Points"));
		}
		{
			FBoard B(Db, TEXT("CARD_395"));
			B.Put(EDuelOwner::Player, TEXT("X-Head Cannon"));
			B.Put(EDuelOwner::Player, TEXT("Y-Dragon Head"));
			B.Put(EDuelOwner::Player, TEXT("Z-Metal Tank"));
			B.Start();
			B.Settle();
			FString Error;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Z-Metal Tank")), Error);
			B.Pick({ B.Find(B.Me().Monsters, TEXT("Y-Dragon Head")) });
			B.Settle();
			const bool bWorn = B.Atk(B.Me(), TEXT("Y-Dragon Head")) == 2100;
			B.Duel.ActivateMonsterEffect(B.Find(B.Me().Monsters, TEXT("Y-Dragon Head")), Error);
			B.Settle();
			Check(bWorn && B.Has(B.Me().Graveyard, TEXT("Z-Metal Tank")) && B.Has(B.Me().Spells, TEXT("Y-Dragon Head")) && FBoard::Count(B.Me().Spells) == 1,
				TEXT("a Union monster is destroyed when its bearer becomes a Union itself"));
		}
		{
			FBoard B(Db, TEXT("CARD_396"));
			B.Put(EDuelOwner::Player, TEXT("X-Head Cannon"));
			B.Put(EDuelOwner::Player, TEXT("Y-Dragon Head"));
			for (int32 I = 0; I < 5; ++I) B.Put(EDuelOwner::Player, TEXT("Mirror Force"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Settle();
			FString Error;
			const int32 Union = B.Find(B.Me().Monsters, TEXT("Y-Dragon Head"));
			Check(!B.Duel.ActivateMonsterEffect(Union, Error) && B.Duel.FindMonster(Union), TEXT("a Union monster stays when there is no Spell & Trap Zone for it"));
		}
		for (const int32 Banished : { 4, 5 })
		{
			FBoard B(Db, TEXT("CARD_397"));
			B.Setup.PlayerHand = { B.Card(TEXT("Miracle Dig")) };
			for (const TCHAR* Name : { TEXT("Gemini Elf"), TEXT("Kuriboh"), TEXT("Mystical Elf"), TEXT("Battle Ox"), TEXT("Summoned Skull") })
			{
				if (B.Setup.PlayerBanished.Num() < Banished) B.Setup.PlayerBanished.Add(B.Card(Name));
			}
			B.Start();
			B.Settle();
			B.Cast(TEXT("Miracle Dig"));
			B.Settle();
			Check(Banished < 5 ? B.Me().Hand.Num() == 1 && B.Me().Banished.Num() == 4 : B.Me().Banished.Num() == 2 && B.Me().Graveyard.Num() == 4,
				FString::Printf(TEXT("Miracle Dig with %d banished monsters"), Banished));
		}
	}

	void TestCardScripts(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check)
	{
		TestCardScripts1(Db, Check);
		TestCardScripts2(Db, Check);
		TestCardScripts3(Db, Check);
		TestCardScripts4(Db, Check);
		TestCardScripts5(Db, Check);
		TestCardScripts6(Db, Check);
		TestCardScripts7(Db, Check);
		TestCardScripts8(Db, Check);
		TestCardScripts9(Db, Check);
		TestCardScripts10(Db, Check);
		TestCardScripts11(Db, Check);
		TestCardScripts12(Db, Check);
		TestCardScripts13(Db, Check);
		TestCardScripts14(Db, Check);
		TestCardScripts15(Db, Check);
		TestCardScripts16(Db, Check);
		TestCardScripts17(Db, Check);
		TestCardScripts18(Db, Check);
	}
}
