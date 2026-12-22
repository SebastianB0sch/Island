// Duel Academy Island - Fusion, Ritual, turn order, battle rule and opponent AI checks.
//
// Small scripted boards with one question each.  Cards are looked up by name.
// Run from -DADuelRulesSelfTest (FDuelRulesSelfTest::Run).

#include "DADuelSystemsSelfTest.h"

#include "DACardRecords.h"
#include "DADuelEngine.h"
#include "DAEffectRuntime.h"

namespace DADuelSystemsSelfTest
{
	using FCheck = TFunctionRef<void(bool, const FString&)>;

	/** A scenario under construction plus the duel it becomes. */
	struct FBoard
	{
		UCardDatabaseSubsystem* Db;
		FDuelEngine Duel;
		FDuelScenario Setup;

		FBoard(UCardDatabaseSubsystem* InDb, const TCHAR* Id) : Db(InDb), Duel(InDb, 4242)
		{
			Setup.Id = Id;
			Setup.Name = Id;
			const int32 Filler = Card(TEXT("Mystical Elf"));
			Setup.PlayerDeck.Init(Filler, 6);
			Setup.OpponentDeck.Init(Filler, 6);
		}

		int32 Card(const TCHAR* Name) const
		{
			for (const auto& Pair : Db->GetCards())
			{
				if (Pair.Value.Name == Name) return Pair.Key;
			}
			return 0;
		}

		void Put(EDuelOwner Side, const TCHAR* Name, EDuelZone Zone = EDuelZone::Monster, bool bFaceDown = false, bool bDefense = false)
		{
			TArray<FDuelScenarioCard>& Field = Side == EDuelOwner::Player ? Setup.PlayerField : Setup.OpponentField;
			FDuelScenarioCard Entry;
			Entry.CardId = Card(Name);
			Entry.Zone = Zone;
			for (const FDuelScenarioCard& Other : Field) if (Other.Zone == Zone) ++Entry.ZoneIndex;
			Entry.bFaceDown = bFaceDown;
			Entry.bDefense = bDefense;
			Field.Add(Entry);
		}

		bool Start()
		{
			FString Error;
			return Duel.StartScenario(Setup, Error);
		}

		int32 Find(const TArray<FDuelCard>& Cards, const TCHAR* Name, int32 Skip = 0) const
		{
			for (const FDuelCard& C : Cards)
			{
				if (C.IsValid() && C.Data.Name == Name && Skip-- == 0) return C.Uid;
			}
			return 0;
		}

		const FDuelSide& Me() const { return Duel.GetSide(EDuelOwner::Player); }
		const FDuelSide& Foe() const { return Duel.GetSide(EDuelOwner::Opponent); }

		bool Offers(int32 CardUid) const
		{
			const FDuelChoiceRequest* Request = Duel.GetPendingChoice();
			return Request && Request->Options.ContainsByPredicate([CardUid](const FDuelChoiceOption& O) { return O.CardUid == CardUid; });
		}

		/** Answers the open question with these cards. */
		bool Pick(const TArray<int32>& CardUids)
		{
			const FDuelChoiceRequest* Request = Duel.GetPendingChoice();
			if (!Request) return false;
			TArray<int32> Ids;
			for (const FDuelChoiceOption& Option : Request->Options) if (CardUids.Contains(Option.CardUid)) Ids.Add(Option.Id);
			FString Error;
			return Ids.Num() == CardUids.Num() && Duel.AnswerChoice(Request->RequestId, Ids, Error);
		}

		void PlayOpponentTurn()
		{
			int32 Guard = 0;
			while (!Duel.IsOver() && (Duel.IsAwaitingAi() || Duel.HasPendingChoice()) && Guard++ < 60)
			{
				if (Duel.HasPendingChoice()) Duel.AutoAnswerPendingChoice();
				else Duel.RunOpponentTurn();
			}
		}
	};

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
		Check(B.Find(B.Me().Monsters, TEXT("Flame Swordsman")) != 0, TEXT("fusion: the Fusion Monster is summoned"));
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
	}
}
