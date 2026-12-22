// Duel Academy Island - small scripted boards for the duel self-tests.

#pragma once

#include "DACardRecords.h"
#include "DADuelEngine.h"
#include "DAEffectRuntime.h"

namespace DADuelSystemsSelfTest
{
	/** A scenario under construction plus the duel it becomes. */
	struct FBoard
	{
		UCardDatabaseSubsystem* Db;
		FDuelEngine Duel;
		FDuelScenario Setup;
		/** Names no card has: such a card is missing from the board, and a test of it proves nothing. */
		inline static TArray<FString> UnknownCards;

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
			UnknownCards.AddUnique(Name);
			return 0;
		}

		void Put(EDuelOwner Side, const TCHAR* Name, EDuelZone Zone = EDuelZone::Monster, bool bFaceDown = false, bool bDefense = false)
		{
			TArray<FDuelScenarioCard>& Field = Side == EDuelOwner::Player ? Setup.PlayerField : Setup.OpponentField;
			FDuelScenarioCard Entry;
			Entry.CardId = Card(Name);
			Entry.Zone = Zone;
			Entry.ZoneIndex = 0;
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

		/** Answers the open question with one of its options that is not a card. */
		bool Choose(int32 OptionId)
		{
			const FDuelChoiceRequest* Request = Duel.GetPendingChoice();
			FString Error;
			return Request && Duel.AnswerChoice(Request->RequestId, { OptionId }, Error);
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

		/** Answers every open question the way a player who just presses "OK" would. */
		void Settle()
		{
			int32 Guard = 0;
			while (Duel.HasPendingChoice() && Guard++ < 40) Duel.AutoAnswerPendingChoice();
		}

		bool Cast(const TCHAR* Name)
		{
			FString Error;
			const int32 Uid = Find(Me().Hand, Name);
			const bool bDone = Duel.ActivateSpell(Uid, Error);
			Settle();
			return bDone;
		}

		/** Springs one of the player's Set Traps. */
		bool Spring(const TCHAR* Name)
		{
			FString Error;
			const bool bDone = Duel.ActivateSetTrap(Find(Me().Spells, Name), Error);
			Settle();
			return bDone;
		}

		/** Attacks with one of the player's monsters; no target name means a direct attack. */
		bool Hit(const TCHAR* Attacker, const TCHAR* Target = nullptr)
		{
			FString Error;
			if (Duel.GetPhase() != EDuelPhase::Battle) Duel.EnterBattlePhase();
			const bool bDone = Duel.Attack(Find(Me().Monsters, Attacker), Target ? Find(Foe().Monsters, Target) : 0, Error);
			Settle();
			return bDone;
		}

		/** Ends the player's turn and lets the opponent play theirs. */
		void PassTurn()
		{
			Duel.EndTurn();
			Settle();
			PlayOpponentTurn();
		}

		int32 Atk(const FDuelSide& Side, const TCHAR* Name) const
		{
			const FDuelCard* Found = Duel.FindMonster(Find(Side.Monsters, Name));
			return Found ? Duel.GetAtk(*Found) : -1;
		}

		static int32 Count(const TArray<FDuelCard>& Cards)
		{
			int32 Total = 0;
			for (const FDuelCard& C : Cards) if (C.IsValid()) ++Total;
			return Total;
		}

		bool Has(const TArray<FDuelCard>& Cards, const TCHAR* Name) const { return Find(Cards, Name) != 0; }
	};

	using FNames = std::initializer_list<const TCHAR*>;
	using FCheck = TFunctionRef<void(bool, const FString&)>;

	/** A board that is written down in one line. */
	struct FCase : FBoard
	{
		explicit FCase(UCardDatabaseSubsystem* InDb) : FBoard(InDb, TEXT("ENGINE_CARD")) {}

		FCase& Mine(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Player, N); return *this; }
		FCase& MineDown(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Player, N, EDuelZone::Monster, true, true); return *this; }
		FCase& MineSet(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Player, N, EDuelZone::SpellTrap, true); return *this; }
		FCase& Theirs(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Opponent, N); return *this; }
		FCase& TheirsUp(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Opponent, N, EDuelZone::Monster, false, true); return *this; }
		FCase& TheirsDown(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Opponent, N, EDuelZone::Monster, true, true); return *this; }
		FCase& TheirsSet(FNames Names) { for (const TCHAR* N : Names) Put(EDuelOwner::Opponent, N, EDuelZone::SpellTrap, true); return *this; }
		FCase& Hand(FNames Names) { for (const TCHAR* N : Names) Setup.PlayerHand.Add(Card(N)); return *this; }
		FCase& TheirHand(FNames Names) { for (const TCHAR* N : Names) Setup.OpponentHand.Add(Card(N)); return *this; }
		FCase& Grave(FNames Names) { for (const TCHAR* N : Names) Setup.PlayerGraveyard.Add(Card(N)); return *this; }
		FCase& TheirGrave(FNames Names) { for (const TCHAR* N : Names) Setup.OpponentGraveyard.Add(Card(N)); return *this; }
		/** At the bottom of the Deck, so that it is not simply drawn. */
		FCase& Deck(FNames Names) { for (const TCHAR* N : Names) Setup.PlayerDeck.Add(Card(N)); return *this; }
		FCase& Extra(FNames Names) { for (const TCHAR* N : Names) Setup.PlayerExtra.Add(Card(N)); return *this; }
		FCase& Go() { Start(); Settle(); return *this; }

		int32 My(const TCHAR* Name) const { return Find(Me().Monsters, Name); }
		int32 Their(const TCHAR* Name) const { return Find(Foe().Monsters, Name); }
		int32 Def(const TCHAR* Name) const { const FDuelCard* C = Duel.FindMonster(My(Name)); return C ? Duel.GetDef(*C) : -1; }
		bool Is(const TCHAR* Name, int32 WantAtk, int32 WantDef) const { return Atk(Me(), Name) == WantAtk && Def(Name) == WantDef; }

		bool Flip(const TCHAR* Name) { FString E; return Duel.FlipSummon(My(Name), E); }
		bool Use(const TCHAR* Name) { FString E; return Duel.ActivateMonsterEffect(My(Name), E); }
		bool Special(const TCHAR* Name) { FString E; const bool b = Duel.SpecialSummon(Find(Me().Hand, Name), E); Settle(); return b; }
		bool Normal(const TCHAR* Name, FNames Tributes = {})
		{
			TArray<int32> Uids;
			for (const TCHAR* T : Tributes) Uids.Add(My(T));
			FString E;
			const bool b = Duel.NormalSummon(Find(Me().Hand, Name), Uids, false, E);
			Settle();
			return b;
		}
		/** Plays a card and points at these cards when it asks. */
		bool CastAt(const TCHAR* Name, const TArray<int32>& Uids)
		{
			FString E;
			const bool b = Duel.ActivateSpell(Find(Me().Hand, Name), E);
			Pick(Uids);
			Settle();
			return b;
		}
		/** The opponent takes their turn; the first time this card may answer, it does. */
		bool Answer(const TCHAR* Name)
		{
			Duel.EndTurn();
			bool bDone = false;
			for (int32 Guard = 0; Guard < 80 && !Duel.IsOver() && (Duel.HasPendingChoice() || Duel.IsAwaitingAi()); ++Guard)
			{
				const FDuelChoiceRequest* R = Duel.GetPendingChoice();
				if (!R) { Duel.RunOpponentTurn(); continue; }
				if (R->Type != EDuelChoiceType::ChainResponse) { Duel.AutoAnswerPendingChoice(); continue; }
				int32 Uid = Find(Me().Spells, Name);
				if (!Uid) Uid = My(Name);
				if (!Uid) Uid = Find(Me().Hand, Name);
				if (!bDone && Uid && Offers(Uid)) bDone = Pick({ Uid });
				else Choose(FDuelEngine::ResponsePassOptionId);
			}
			return bDone;
		}
		int32 MyCount() const { return Count(Me().Monsters); }
		int32 TheirCount() const { return Count(Foe().Monsters); }
		int32 MySpells() const { return Count(Me().Spells); }
		int32 TheirSpells() const { return Count(Foe().Spells); }
	};

	/** One question per scripted card (DADuelCardScriptSelfTest.cpp). */
	void TestCardScripts(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check);

	/** The same for the cards the engine knows without a script (DADuelEngineCardSelfTest.cpp). */
	void TestEngineCards(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check);

	/** Fine print: how many cards, whose choice, which position, how long (DADuelCardRulingSelfTest.cpp). */
	void TestCardRulings(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check);
}
