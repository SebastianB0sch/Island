// Duel Academy Island - Fusion, Ritual, turn order, battle rule and opponent AI checks.
//
// Small scripted boards with one question each.  Cards are looked up by name.
// Run from -DADuelRulesSelfTest (FDuelRulesSelfTest::Run).

#include "DADuelSystemsSelfTest.h"

#include "DACardRecords.h"
#include "DADuelEngine.h"
#include "DADuelTestBoard.h"
#include "DAEffectRuntime.h"

namespace DADuelSystemsSelfTest
{
	using FCheck = TFunctionRef<void(bool, const FString&)>;

	void TestFusionMaterials(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		FBoard B(Db, TEXT("SYS_FUSION"));
		B.Setup.PlayerHand = { B.Card(TEXT("Polymerization")), B.Card(TEXT("Flame Manipulator")), B.Card(TEXT("Masaki the Legendary Swordsman")) };
		B.Setup.PlayerExtra = { B.Card(TEXT("Flame Swordsman")) };
		B.Put(EDuelOwner::Player, TEXT("Flame Manipulator"));
		B.Start();
		FString Error;
		const int32 InHand = B.Find(B.Me().Hand, TEXT("Flame Manipulator"));
		const int32 OnField = B.Find(B.Me().Monsters, TEXT("Flame Manipulator"));
		B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Polymerization")), Error);
		Check(B.Offers(InHand) && B.Offers(OnField), TEXT("fusion: the player chooses between two copies of a material"));
		B.Pick({ InHand });
		const FDuelCard* Fused = B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Flame Swordsman")));
		Check(Fused != nullptr, TEXT("fusion: the Fusion Monster is summoned"));
		B.Choose(2);
		Check(Fused && Fused->Position == EDuelPosition::Defense, TEXT("fusion: the player chooses the battle position"));
		Check(B.Duel.FindMonster(OnField) != nullptr && B.Find(B.Me().Graveyard, TEXT("Flame Manipulator")) == InHand,
			TEXT("fusion: only the chosen material is used"));
		Check(B.Find(B.Me().Graveyard, TEXT("Polymerization")) != 0, TEXT("fusion: Polymerization goes to the Graveyard afterwards"));
	}

	void TestPowerBond(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		FBoard B(Db, TEXT("SYS_POWER_BOND"));
		B.Setup.PlayerHand = { B.Card(TEXT("Power Bond")), B.Card(TEXT("Cyber Dragon")), B.Card(TEXT("Cyber Dragon")) };
		B.Setup.PlayerExtra = { B.Card(TEXT("Cyber Twin Dragon")) };
		B.Start();
		FString Error;
		B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Power Bond")), Error);
		const FDuelCard* Twin = B.Duel.FindMonster(B.Find(B.Me().Monsters, TEXT("Cyber Twin Dragon")));
		Check(Twin && B.Duel.GetAtk(*Twin) == Twin->Data.Atk * 2, TEXT("Power Bond doubles the ATK of the Fusion Monster"));
		B.Choose(1);
		const int32 Recoil = Twin ? Twin->Data.Atk : 0;
		B.Duel.EndTurn();
		Check(B.Me().LP == 8000 - Recoil, TEXT("Power Bond costs its user the original ATK in the End Phase"));
	}

	void TestFusionGateAndContactFusion(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		{
			FBoard B(Db, TEXT("SYS_FUSION_GATE"));
			B.Setup.PlayerHand = { B.Card(TEXT("Fusion Gate")), B.Card(TEXT("Flame Manipulator")), B.Card(TEXT("Masaki the Legendary Swordsman")) };
			B.Setup.PlayerExtra = { B.Card(TEXT("Flame Swordsman")) };
			B.Start();
			FString Error;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Fusion Gate")), Error);
			const int32 Gate = B.Me().Field.Uid;
			Check(B.Duel.GetSpellTrapActions(Gate).Num() == 1, TEXT("Fusion Gate offers a Fusion Summon while the materials are there"));
			Check(B.Duel.ActivateFieldEffect(Gate, Error) && B.Find(B.Me().Monsters, TEXT("Flame Swordsman")) != 0,
				TEXT("Fusion Gate summons without Polymerization"));
			Check(B.Me().Banished.Num() == 2, TEXT("Fusion Gate banishes the materials"));
			Check(B.Duel.GetSpellTrapActions(Gate).Num() == 0, TEXT("Fusion Gate offers nothing without materials"));
		}
		{
			FBoard B(Db, TEXT("SYS_CONTACT"));
			B.Setup.PlayerExtra = { B.Card(TEXT("XYZ-Dragon Cannon")) };
			B.Put(EDuelOwner::Player, TEXT("X-Head Cannon"));
			B.Put(EDuelOwner::Player, TEXT("Y-Dragon Head"));
			B.Put(EDuelOwner::Player, TEXT("Z-Metal Tank"));
			B.Start();
			FString Error;
			const int32 X = B.Find(B.Me().Monsters, TEXT("X-Head Cannon"));
			const bool bOffered = B.Duel.GetMonsterActions(X).ContainsByPredicate([](const FDuelActionInfo& A) { return A.Action == EDuelAction::ContactFusion; });
			Check(bOffered && B.Duel.ContactFusion(X, Error), TEXT("X, Y and Z on the field can be combined"));
			Check(B.Find(B.Me().Monsters, TEXT("XYZ-Dragon Cannon")) != 0 && B.Me().Banished.Num() == 3,
				TEXT("XYZ-Dragon Cannon replaces its three banished materials"));
		}
	}

	void TestRituals(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		int32 Summoned = 0;
		for (const FRitualRecipeDef& Recipe : Db->GetRituals())
		{
			FBoard B(Db, TEXT("SYS_RITUAL"));
			B.Setup.PlayerHand = { Recipe.RitualSpell, Recipe.Monster, B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			FString Error;
			const FCardRecord* Spell = Db->FindCard(Recipe.RitualSpell);
			const FCardRecord* Monster = Db->FindCard(Recipe.Monster);
			if (Spell && Monster && B.Duel.ActivateSpell(B.Find(B.Me().Hand, *Spell->Name), Error)
				&& B.Find(B.Me().Monsters, *Monster->Name) != 0 && B.Find(B.Me().Graveyard, TEXT("Blue-Eyes White Dragon")) != 0)
			{
				++Summoned;
			}
		}
		Check(Db->GetRituals().Num() >= 22 && Summoned == Db->GetRituals().Num(),
			FString::Printf(TEXT("ritual: every recipe summons its monster (%d of %d)"), Summoned, Db->GetRituals().Num()));
		{
			FBoard B(Db, TEXT("SYS_RITUAL_PICK"));
			B.Setup.PlayerHand = { B.Card(TEXT("Incandescent Ordeal")), B.Card(TEXT("Legendary Flame Lord")),
				B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Blue-Eyes White Dragon")) };
			B.Start();
			FString Error;
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Incandescent Ordeal")), Error);
			const int32 Elf = B.Find(B.Me().Hand, TEXT("Mystical Elf"));
			const int32 Gemini = B.Find(B.Me().Hand, TEXT("Gemini Elf"));
			Check(B.Offers(Elf) && B.Offers(Gemini) && !B.Offers(B.Find(B.Me().Hand, TEXT("Legendary Flame Lord"))),
				TEXT("ritual: the player chooses the Tributes, never the Ritual Monster itself"));
			B.Pick({ Elf });
			Check(B.Duel.HasPendingChoice() && !B.Offers(Elf), TEXT("ritual: more Tributes are asked for until the Levels suffice"));
			B.Pick({ Gemini });
			Check(B.Find(B.Me().Monsters, TEXT("Legendary Flame Lord")) != 0 && B.Me().Hand.Num() == 1,
				TEXT("ritual: the chosen Tributes are used and Blue-Eyes stays in the hand"));
		}
		{
			FBoard B(Db, TEXT("SYS_ABYSS"));
			B.Setup.PlayerHand = { B.Card(TEXT("Contract with the Abyss")), B.Card(TEXT("Dark Master - Zorc")), B.Card(TEXT("Red-Eyes B. Dragon")) };
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Start();
			const int32 Contract = B.Find(B.Me().Hand, TEXT("Contract with the Abyss"));
			const bool bWithSeven = B.Duel.GetHandActions(Contract).ContainsByPredicate([](const FDuelActionInfo& A) { return A.Action == EDuelAction::ActivateSpell; });
			Check(!bWithSeven, TEXT("Contract with the Abyss needs Tributes of exactly the monster's Level"));
			FBoard Exact(Db, TEXT("SYS_ABYSS_EXACT"));
			Exact.Setup.PlayerHand = { B.Card(TEXT("Contract with the Abyss")), B.Card(TEXT("Dark Master - Zorc")), B.Card(TEXT("Gemini Elf")) };
			Exact.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			Exact.Start();
			FString Error;
			Exact.Duel.ActivateSpell(Exact.Find(Exact.Me().Hand, TEXT("Contract with the Abyss")), Error);
			Check(Exact.Find(Exact.Me().Monsters, TEXT("Dark Master - Zorc")) != 0, TEXT("Contract with the Abyss summons any DARK Ritual Monster"));
		}
	}

	void TestMonsterEffectChoices(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		FBoard B(Db, TEXT("SYS_THUNDER_GIANT"));
		B.Setup.PlayerHand = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Gemini Elf")) };
		B.Put(EDuelOwner::Player, TEXT("Elemental Hero Thunder Giant"));
		B.Put(EDuelOwner::Player, TEXT("7 Colored Fish"));
		B.Put(EDuelOwner::Opponent, TEXT("La Jinn the Mystical Genie of the Lamp"));
		B.Put(EDuelOwner::Opponent, TEXT("Blue-Eyes White Dragon"));
		B.Start();
		FString Error;
		const int32 Giant = B.Find(B.Me().Monsters, TEXT("Elemental Hero Thunder Giant"));
		const int32 Jinn = B.Find(B.Foe().Monsters, TEXT("La Jinn the Mystical Genie of the Lamp"));
		B.Duel.ActivateMonsterEffect(Giant, Error);
		Check(B.Offers(Jinn) && !B.Offers(B.Find(B.Foe().Monsters, TEXT("Blue-Eyes White Dragon"))),
			TEXT("Thunder Giant: the player picks a target with less original ATK"));
		B.Pick({ Jinn });
		const int32 Elf = B.Find(B.Me().Hand, TEXT("Mystical Elf"));
		B.Pick({ Elf });
		Check(!B.Duel.FindMonster(Jinn) && B.Me().Hand.Num() == 1 && B.Find(B.Me().Graveyard, TEXT("Mystical Elf")) == Elf,
			TEXT("Thunder Giant: the chosen card is discarded and the target destroyed"));
		Check(!B.Duel.ActivateMonsterEffect(Giant, Error), TEXT("Thunder Giant works once per turn"));
	}

	void TestBattleRules(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		{
			FBoard B(Db, TEXT("SYS_ATTACKED"));
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			FString Error;
			const int32 Elf = B.Find(B.Me().Monsters, TEXT("Gemini Elf"));
			B.Duel.EnterBattlePhase();
			B.Duel.Attack(Elf, 0, Error);
			B.Duel.EndBattlePhase();
			Check(B.Foe().LP == 8000 - 1900, TEXT("battle: a direct attack deals the monster's ATK"));
			Check(!B.Duel.ChangePosition(Elf, Error), TEXT("battle: a monster that attacked keeps its position this turn"));
		}
		{
			UCardDatabaseSubsystem* Cards = Db;
			FDuelEngine D(Cards, 7);
			D.SetFirstTurn(EDuelFirstTurn::Opponent);
			const FString DeckId = Cards->GetDecks()[0].Id;
			FString Error;
			D.Start(DeckId, DeckId, Error);
			Check(!D.IsPlayerTurn() && D.IsAwaitingAi(), TEXT("turn order: the opponent can go first"));
			int32 Guard = 0;
			while ((D.IsAwaitingAi() || D.HasPendingChoice()) && Guard++ < 60)
			{
				if (D.HasPendingChoice()) D.AutoAnswerPendingChoice();
				else D.RunOpponentTurn();
			}
			Check(D.IsPlayerTurn() && D.GetSide(EDuelOwner::Player).LP == 8000, TEXT("turn order: nobody attacks on the first turn"));
			D.EnterBattlePhase();
			Check(D.GetPhase() == EDuelPhase::Battle, TEXT("turn order: the second duelist may attack"));
		}
	}

	/** Scripts speak of "self" and "opponent": they must read the same from either seat. */
	void TestBothSeats(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		for (EDuelOwner Seat : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			const TCHAR* Name = Seat == EDuelOwner::Player ? TEXT("player") : TEXT("opponent");
			FBoard B(Db, TEXT("SYS_SEATS"));
			TArray<int32>& Hand = Seat == EDuelOwner::Player ? B.Setup.PlayerHand : B.Setup.OpponentHand;
			Hand = { B.Card(TEXT("Mystical Elf")), B.Card(TEXT("Mystical Elf")) };
			B.Put(Seat, TEXT("Muka Muka"));
			B.Put(Seat, TEXT("Cure Mermaid"));
			B.Start();
			const FDuelCard* Muka = B.Duel.FindMonster(B.Find(B.Duel.GetSide(Seat).Monsters, TEXT("Muka Muka")));
			Check(Muka && B.Duel.GetAtk(*Muka) == Muka->Data.Atk + 300 * B.Duel.GetSide(Seat).Hand.Num(),
				FString::Printf(TEXT("continuous effects work for the %s"), Name));
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			// Turns 1 and 3 are the player's, turn 2 is the opponent's.
			Check(B.Duel.GetSide(Seat).LP == (Seat == EDuelOwner::Player ? 9600 : 8800), FString::Printf(TEXT("Standby Phase effects work for the %s"), Name));
		}
		// Selectors: "your Deck" and "your opponent's Graveyard" depend on who controls the card.
		for (EDuelOwner Seat : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			const bool bPlayer = Seat == EDuelOwner::Player;
			const TCHAR* Name = bPlayer ? TEXT("player") : TEXT("opponent");
			FBoard B(Db, TEXT("SYS_SELECTORS"));
			const int32 Lure = B.Card(TEXT("Mystical Elf"));
			B.Setup.PlayerGraveyard = { Lure, Lure };
			B.Setup.OpponentGraveyard = { Lure, Lure };
			B.Put(Seat, TEXT("Keldo"));
			B.Start();
			FDuelCard* Keldo = B.Duel.FindMonster(B.Find(B.Duel.GetSide(Seat).Monsters, TEXT("Keldo")));
			if (Keldo) B.Duel.GetEffectRuntime()->OnDestroyed(*Keldo, true, TEXT("battle"), false);
			if (B.Duel.HasPendingChoice()) B.Duel.AutoAnswerPendingChoice();
			Check((bPlayer ? B.Foe() : B.Me()).Graveyard.Num() == 0 && (bPlayer ? B.Me() : B.Foe()).Graveyard.Num() == 2,
				FString::Printf(TEXT("\"your opponent's Graveyard\" is the other side for the %s"), Name));
		}
	}

	void TestOpponentAi(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		{
			FBoard B(Db, TEXT("SYS_AI_LETHAL"));
			B.Setup.PlayerLp = 1800;
			B.Put(EDuelOwner::Opponent, TEXT("7 Colored Fish"));
			B.Start();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			Check(B.Duel.IsOver() && B.Me().LP == 0, TEXT("AI: takes a winning direct attack"));
		}
		{
			FBoard B(Db, TEXT("SYS_AI_SAFE"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Put(EDuelOwner::Opponent, TEXT("7 Colored Fish"));
			B.Start();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			Check(B.Find(B.Foe().Monsters, TEXT("7 Colored Fish")) != 0 && B.Foe().LP == 8000, TEXT("AI: does not attack into a stronger monster"));
		}
		{
			FBoard B(Db, TEXT("SYS_AI_TARGET"));
			B.Setup.OpponentHand = { B.Card(TEXT("Tribute to the Doomed")), B.Card(TEXT("Mystical Elf")) };
			B.Put(EDuelOwner::Player, TEXT("Mystical Elf"));
			B.Put(EDuelOwner::Player, TEXT("Blue-Eyes White Dragon"));
			B.Start();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			Check(B.Find(B.Me().Monsters, TEXT("Blue-Eyes White Dragon")) == 0 && B.Find(B.Me().Monsters, TEXT("Mystical Elf")) != 0,
				TEXT("AI: spends removal on the biggest threat"));
		}
		{
			FBoard B(Db, TEXT("SYS_AI_FUSION"));
			B.Setup.OpponentHand = { B.Card(TEXT("Power Bond")), B.Card(TEXT("Cyber Dragon")), B.Card(TEXT("Cyber Dragon")), B.Card(TEXT("Cyber Dragon")) };
			B.Setup.OpponentExtra = { B.Card(TEXT("Cyber Twin Dragon")), B.Card(TEXT("Cyber End Dragon")) };
			B.Start();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			Check(B.Duel.IsOver() && B.Me().LP == 0, TEXT("AI: finds the Power Bond that wins the duel"));
		}
		for (const bool bPlans : { true, false })
		{
			// One Vorse Raider has to fall so that the other can attack directly for the win.
			FBoard B(Db, TEXT("SYS_AI_TRADE"));
			B.Setup.PlayerLp = 1900;
			B.Put(EDuelOwner::Player, TEXT("Vorse Raider"));
			B.Put(EDuelOwner::Opponent, TEXT("Vorse Raider"));
			B.Put(EDuelOwner::Opponent, TEXT("Vorse Raider"));
			FDuelAiProfile Profile;
			Profile.Aggression = 0.2f;
			Profile.bPlanBattles = bPlans;
			B.Duel.SetAiProfile(EDuelOwner::Opponent, Profile);
			B.Start();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			Check((B.Duel.IsOver() && B.Me().LP == 0) == bPlans, bPlans ? TEXT("AI: trades a monster when the next attack then wins") : TEXT("AI: a beginner does not see the win behind a trade"));
		}
		{
			// Both can attack directly: together that wins, stopping to destroy a monster does not.
			FBoard B(Db, TEXT("SYS_AI_DIRECT"));
			B.Setup.PlayerLp = 2600;
			B.Put(EDuelOwner::Player, TEXT("Cyber-Stein"));
			B.Put(EDuelOwner::Opponent, TEXT("Umi"), EDuelZone::Field);
			B.Put(EDuelOwner::Opponent, TEXT("Amphibious Bugroth MK-3"));
			B.Put(EDuelOwner::Opponent, TEXT("Amphibious Bugroth MK-3"));
			B.Start();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			Check(B.Duel.IsOver() && B.Me().LP == 0, TEXT("AI: adds up its direct attacks"));
		}
		for (const int32 Level : { 1, 2 })
		{
			FBoard B(Db, TEXT("SYS_AI_SET"));
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			FDuelAiProfile Profile;
			Profile.Difficulty = Level;
			B.Duel.SetAiProfile(EDuelOwner::Opponent, Profile);
			B.Start();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			Check(B.Has(B.Me().Monsters, TEXT("Kuriboh")) == (Level == 1), Level == 1 ? TEXT("AI: a beginner is afraid of a Set monster") : TEXT("AI: attacks a Set monster"));
		}
	}

	/** Bugs the timed duels brought to light, and the rules they rest on. */
	void TestTimedDuelRules(UCardDatabaseSubsystem* Db, FCheck Check)
	{
		FString Error;
		{
			FBoard B(Db, TEXT("SYS_SET_SPELL"));
			B.Setup.PlayerHand = { B.Card(TEXT("Raigeki")), B.Card(TEXT("Umi")), B.Card(TEXT("Dian Keto the Cure Master")) };
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			const int32 Raigeki = B.Find(B.Me().Hand, TEXT("Raigeki"));
			const int32 Keto = B.Find(B.Me().Hand, TEXT("Dian Keto the Cure Master"));
			const bool bOffered = B.Duel.GetHandActions(Raigeki).ContainsByPredicate([](const FDuelActionInfo& A) { return A.Action == EDuelAction::SetSpellTrap; });
			Check(bOffered && B.Duel.SetSpellTrap(Raigeki, Error) && B.Duel.SetSpellTrap(Keto, Error), TEXT("a Normal Spell can be Set"));
			Check(!B.Duel.SetSpellTrap(B.Find(B.Me().Hand, TEXT("Umi")), Error), TEXT("a Field Spell cannot be Set"));
			Check(B.Duel.ActivateSetSpell(Raigeki, Error) && B.Has(B.Me().Graveyard, TEXT("Raigeki")) && !B.Has(B.Foe().Monsters, TEXT("Gemini Elf")),
				TEXT("a Set Normal Spell can be activated in the same turn"));
			B.Duel.EnterBattlePhase();
			Check(!B.Duel.ActivateSetSpell(Keto, Error) && B.Me().LP == 8000, TEXT("a Set Normal Spell waits for the Main Phase"));
		}
		{
			FBoard B(Db, TEXT("SYS_SWORDS_EMPTY"));
			B.Setup.PlayerHand = { B.Card(TEXT("Swords of Revealing Light")) };
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Cast(TEXT("Swords of Revealing Light"));
			B.Hit(TEXT("Gemini Elf"));
			Check(B.Foe().LP == 6100, TEXT("Swords of Revealing Light never binds its own side, not even against an empty field"));
		}
		for (const bool bSet : { false, true })
		{
			FBoard B(Db, TEXT("SYS_LAST_DISCARD"));
			B.Setup.PlayerHand = { B.Card(TEXT("Back to Square One")), B.Card(TEXT("Kuriboh")) };
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			const int32 Uid = B.Find(B.Me().Hand, TEXT("Back to Square One"));
			const bool bPlayed = bSet ? B.Duel.SetSpellTrap(Uid, Error) && B.Duel.ActivateSetSpell(Uid, Error) : B.Duel.ActivateSpell(Uid, Error);
			B.Settle();
			Check(bPlayed && B.Has(B.Me().Graveyard, TEXT("Kuriboh")) && !B.Has(B.Foe().Monsters, TEXT("Gemini Elf")),
				bSet ? TEXT("Back to Square One, Set before, discards the last card in the hand") : TEXT("Back to Square One can discard the last other card"));
		}
		{
			FBoard B(Db, TEXT("SYS_NO_DISCARD"));
			B.Setup.PlayerHand = { B.Card(TEXT("Back to Square One")) };
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Start();
			Check(!B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Back to Square One")), Error), TEXT("Back to Square One cannot discard itself"));
		}
		{
			FBoard B(Db, TEXT("SYS_MANJU"));
			B.Setup.PlayerHand = { B.Card(TEXT("Manju of the Ten Thousand Hands")) };
			B.Setup.PlayerDeck = { B.Card(TEXT("Black Luster Ritual")), B.Card(TEXT("Gemini Elf")), B.Card(TEXT("Raigeki")) };
			B.Start();
			B.Duel.NormalSummon(B.Find(B.Me().Hand, TEXT("Manju of the Ten Thousand Hands")), {}, false, Error);
			B.Settle();
			Check(B.Has(B.Me().Hand, TEXT("Black Luster Ritual")), TEXT("Manju of the Ten Thousand Hands finds a Ritual Spell"));
		}
		{
			FBoard B(Db, TEXT("SYS_OWN_TOKENS"));
			B.Setup.PlayerHand = { B.Card(TEXT("Multiply")) };
			B.Put(EDuelOwner::Player, TEXT("Kuriboh"));
			B.Put(EDuelOwner::Player, TEXT("Token Feastevil"), EDuelZone::SpellTrap, true);
			B.Start();
			B.Duel.ActivateQuickPlayFromHand(B.Find(B.Me().Hand, TEXT("Multiply")), Error);
			const int32 Trap = B.Find(B.Me().Spells, TEXT("Token Feastevil"));
			Check(B.Offers(Trap), TEXT("a Set Trap is offered when the own Quick-Play Spell sets it off"));
			B.Pick({ Trap });
			B.Settle();
			Check(B.Foe().LP == 6500, TEXT("Token Feastevil burns for the five own Tokens"));
		}
		{
			FBoard B(Db, TEXT("SYS_LILY_DIRECT"));
			B.Put(EDuelOwner::Player, TEXT("Injection Fairy Lily"));
			B.Start();
			B.Hit(TEXT("Injection Fairy Lily"));
			Check(B.Me().LP == 6000 && B.Foe().LP == 4600, TEXT("Injection Fairy Lily can boost a direct attack"));
			Check(B.Atk(B.Me(), TEXT("Injection Fairy Lily")) == 400, TEXT("the boost ends with the Damage Step of a direct attack"));
		}
		{
			FBoard B(Db, TEXT("SYS_EXODIA_CHOICE"));
			B.Setup.PlayerHand = { B.Card(TEXT("Exodia the Forbidden One")), B.Card(TEXT("Left Arm of the Forbidden One")),
				B.Card(TEXT("Right Arm of the Forbidden One")), B.Card(TEXT("Left Leg of the Forbidden One")), B.Card(TEXT("Monster Reincarnation")), B.Card(TEXT("Kuriboh")) };
			B.Setup.PlayerGraveyard = { B.Card(TEXT("Right Leg of the Forbidden One")), B.Card(TEXT("Gemini Elf")) };
			B.Start();
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Monster Reincarnation")), Error);
			B.Pick({ B.Find(B.Me().Hand, TEXT("Kuriboh")) });
			B.Pick({ B.Find(B.Me().Graveyard, TEXT("Right Leg of the Forbidden One")) });
			Check(B.Duel.IsOver() && B.Duel.GetWinner() == EDuelOwner::Player, TEXT("Exodia wins the moment an answer completes the hand"));
		}
		{
			FBoard B(Db, TEXT("SYS_CONTACT_DOWN"));
			B.Setup.PlayerExtra = { B.Card(TEXT("XYZ-Dragon Cannon")) };
			B.Put(EDuelOwner::Player, TEXT("X-Head Cannon"), EDuelZone::Monster, true, true);
			B.Put(EDuelOwner::Player, TEXT("Y-Dragon Head"));
			B.Put(EDuelOwner::Player, TEXT("Z-Metal Tank"));
			B.Start();
			B.Duel.ContactFusion(B.Find(B.Me().Monsters, TEXT("Y-Dragon Head")), Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("XYZ-Dragon Cannon")) && B.Me().Banished.Num() == 3, TEXT("a face-down monster can be banished for XYZ-Dragon Cannon"));
		}
		{
			FBoard B(Db, TEXT("SYS_ANT_POSITION"));
			B.Setup.PlayerHand = { B.Card(TEXT("Multiplication of Ants")) };
			B.Put(EDuelOwner::Player, TEXT("Pinch Hopper"));
			B.Start();
			B.Duel.ActivateSpell(B.Find(B.Me().Hand, TEXT("Multiplication of Ants")), Error);
			Check(B.Duel.HasPendingChoice() && B.Duel.GetPendingChoice()->Prompt.Contains(TEXT("position")), TEXT("the player chooses the position of the Army Ant Tokens"));
		}
		{
			FBoard B(Db, TEXT("SYS_WIN_THIS_TURN"));
			B.Setup.Objective = TEXT("win_this_turn");
			B.Setup.TurnLimit = 1;
			B.Setup.PlayerDeck.Reset();
			B.Setup.OpponentDeck.Reset();
			B.Put(EDuelOwner::Player, TEXT("Gemini Elf"));
			B.Start();
			B.Duel.EndTurn();
			B.PlayOpponentTurn();
			Check(B.Duel.IsOver() && B.Duel.GetWinner() == EDuelOwner::Opponent, TEXT("a timed duel is lost when its last turn ends"));
		}
		{
			// The opponent stole this monster before the duel begins; the equipment goes, the monster comes home.
			FBoard B(Db, TEXT("SYS_STOLEN"));
			B.Setup.PlayerHand = { B.Card(TEXT("Mystical Space Typhoon")) };
			B.Put(EDuelOwner::Opponent, TEXT("Gemini Elf"));
			B.Setup.OpponentField.Last().bStolen = true;
			B.Put(EDuelOwner::Opponent, TEXT("Snatch Steal"), EDuelZone::SpellTrap);
			B.Setup.OpponentField.Last().AttachedTo = 0;
			B.Setup.bStartInMainPhase = true;
			B.Start();
			Check(B.Me().LP == 8000, TEXT("a timed duel opens in the Main Phase, after the Standby Phase"));
			B.Duel.ActivateQuickPlayFromHand(B.Find(B.Me().Hand, TEXT("Mystical Space Typhoon")), Error);
			B.Settle();
			Check(B.Has(B.Me().Monsters, TEXT("Gemini Elf")) && !B.Has(B.Foe().Monsters, TEXT("Gemini Elf")), TEXT("a stolen monster returns when Snatch Steal leaves the field"));
		}
	}

	void Run(UCardDatabaseSubsystem* Database, FCheck Check)
	{
		if (!Database || Database->GetCards().Num() == 0)
		{
			Check(false, TEXT("duel system checks: the card database is loaded"));
			return;
		}
		TestFusionMaterials(Database, Check);
		TestPowerBond(Database, Check);
		TestFusionGateAndContactFusion(Database, Check);
		TestRituals(Database, Check);
		TestMonsterEffectChoices(Database, Check);
		TestBattleRules(Database, Check);
		TestBothSeats(Database, Check);
		TestOpponentAi(Database, Check);
		TestTimedDuelRules(Database, Check);
		TestCardScripts(Database, Check);
		TestEngineCards(Database, Check);
		TestCardRulings(Database, Check);
	}
}
