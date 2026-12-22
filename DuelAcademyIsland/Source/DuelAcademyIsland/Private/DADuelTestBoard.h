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

	/** One question per scripted card (DADuelCardScriptSelfTest.cpp). */
	void TestCardScripts(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check);

	/** The same for the cards the engine knows without a script (DADuelEngineCardSelfTest.cpp). */
	void TestEngineCards(UCardDatabaseSubsystem* Db, TFunctionRef<void(bool, const FString&)> Check);
}
