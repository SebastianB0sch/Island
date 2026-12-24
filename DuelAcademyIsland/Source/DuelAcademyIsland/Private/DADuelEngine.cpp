#include "DADuelEngine.h"

#include "DAEffectRuntime.h"
#include "DuelAcademyIsland.h"
#include "DACardRecords.h"

#include "Math/RandomStream.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	constexpr int32 StartingLP = 8000;
	/**
	 * Upper Life Point bound (D9): effect-script amounts are clamped at read
	 * time and GainLp clamps the accumulator, so a malformed Content/Data
	 * script can inflate LP but never int32-overflow the counter.  Unreachable
	 * through legitimate card effects.
	 */
	constexpr int32 MaxLifePoints = 1000000000;

	const TSet<FString>& NormalSummonLockedNames()
	{
		static const TSet<FString> Names = {
			TEXT("Winged Kuriboh LV10"),
			TEXT("Ocean Dragon Lord - Neo-Daedalus"),
			TEXT("Spirit of Flames"),
			TEXT("Inferno"),
			TEXT("Aqua Spirit"),
			TEXT("Fenrir"),
			TEXT("Garuda the Wind Spirit"),
			TEXT("Silpheed"),
			TEXT("Harpie Lady Sisters"),
			TEXT("F.G.D."),
		};
		return Names;
	}

	bool IsFieldSpellName(const FString& Name)
	{
		return Name == TEXT("Umi")
			|| Name == TEXT("A Legendary Ocean")
			|| Name == TEXT("Umiiruka")
			|| Name == TEXT("Rising Air Current")
			|| Name == TEXT("Harpies' Hunting Ground")
			|| Name == TEXT("Skyscraper");
	}

	bool IsEquipName(const FString& Name)
	{
		return Name == TEXT("Black Pendant")
			|| Name == TEXT("Burning Spear")
			|| Name == TEXT("Salamandra")
			|| Name == TEXT("Gust Fan")
			|| Name == TEXT("Steel Shell")
			|| Name == TEXT("Power of Kaishin")
			|| Name == TEXT("Cyber Shield")
			|| Name == TEXT("United We Stand")
			|| Name == TEXT("Mage Power")
			|| Name == TEXT("Fusion Weapon")
			|| Name == TEXT("Snatch Steal")
			|| Name == TEXT("Premature Burial")
			|| Name == TEXT("Autonomous Action Unit");
	}

	bool IsContinuousTrapName(const FString& Name)
	{
		return Name == TEXT("Call of the Haunted") || Name == TEXT("Backfire");
	}

	bool IsManualTrapName(const FString& Name)
	{
		return Name == TEXT("Call of the Haunted")
			|| Name == TEXT("Backfire")
			|| Name == TEXT("Spiritual Fire Art - Kurenai")
			|| Name == TEXT("Spiritual Water Art - Aoi")
			|| Name == TEXT("Spiritual Wind Art - Miyabi");
	}

}

FDuelEngine::FDuelEngine(UCardDatabaseSubsystem* InDatabase, int32 InSeed)
	: Database(InDatabase)
	, Random(InSeed)
	, Seed(InSeed)
{
	Player.Owner = EDuelOwner::Player;
	Player.Name = TEXT("You");
	Opponent.Owner = EDuelOwner::Opponent;
	Opponent.Name = TEXT("Jaden Yuki");

	EffectRuntime = MakeUnique<FDAEffectRuntime>(this);
	FString EffectError;
	if (!EffectRuntime->LoadDefaultScripts(EffectError))
	{
		UE_LOG(LogDuelAcademyIsland, Warning, TEXT("Effect runtime skipped scripts: %s"), *EffectError);
	}
}

FDuelEngine::~FDuelEngine() = default;

// ---------------------------------------------------------------------------
// Rules state reset
// ---------------------------------------------------------------------------

void FDuelEngine::ResetTransientRulesState()
{
	PendingChoices.Reset();
	ChoiceResolvers.Reset();
	PendingActivationCleanupUids.Reset();
	NextChoiceRequestId = 1;

	ChainLinks.Reset();
	LastResolvedChain.Reset();
	ResolvedChainOrder.Reset();
	ChainEffectResolver.Reset();

	ResultStats.Reset();
	bScenarioObjectiveComplete = false;

	DeferredContinuations.Reset();
	bRunningContinuations = false;
	PlayerPassTurn = -1;
	AiTurnStage = EAiTurnStage::Idle;
	AiAttempts.Reset();
}

void FDuelEngine::ResetDuelState()
{
	Player = FDuelSide();
	Player.Owner = EDuelOwner::Player;
	Player.Name = TEXT("You");
	Player.LP = StartingLP;
	Player.Monsters.SetNum(5);
	Player.Spells.SetNum(5);

	Opponent = FDuelSide();
	Opponent.Owner = EDuelOwner::Opponent;
	Opponent.Name = OpponentDisplayName;
	Opponent.LP = StartingLP;
	Opponent.Monsters.SetNum(5);
	Opponent.Spells.SetNum(5);

	ActiveSide = EDuelOwner::Player;
	Phase = EDuelPhase::Main1;
	TurnNumber = 0;
	bDamageStepWindow = false;
	BattleAttackerUid = 0;
	BattleTargetUid = 0;
	BattleFlippedUid = 0;
	AnnouncedTrapUid = 0;
	LastDamageReason.Reset();
	bStarted = false;
	bWinnerSet = false;
	bDraw = false;
	Winner = EDuelOwner::Player;
	bAwaitingDiscard = false;
	bAiTurnPending = false;
	bAiRunning = false;
	bPlayerEndHandoffDeferred = false;
	LastAiMessage.Reset();
	UidCounter = 0;

	LogEntries.Reset();
	VisualEvents.Reset();
	ResetTransientRulesState();
	bApplyingBattleDamage = false;

	bScenarioActive = false;
	ActiveScenario = FDuelScenario();
	ScenarioPlayerTurns = 0;
	DuelTurnLimit = 0;
	DuelTimeLimitSeconds = 0.f;
	ScenarioElapsedSeconds = 0.f;

	AnteState.bTransferred = false;
	AnteState.bPlayerWon = false;
	AnteState.WinnerCardId = 0;
	AnteState.LoserCardId = 0;
	AnteState.PlayerCardUid = 0;
	AnteState.OpponentCardUid = 0;
	AnteState.Note.Reset();
	if (EffectRuntime)
	{
		EffectRuntime->ResetForNewDuel();
	}
}

// ---------------------------------------------------------------------------
// Setup and turn flow
// ---------------------------------------------------------------------------

FDuelCard FDuelEngine::MakeCard(int32 CardId, EDuelOwner Owner, bool bExtra)
{
	FDuelCard Card;
	Card.Uid = ++UidCounter;
	Card.Owner = Owner;
	Card.Controller = Owner;
	Card.bExtra = bExtra;
	if (Database)
	{
		if (const FCardRecord* Record = Database->FindCard(CardId))
		{
			Card.Data = *Record;
		}
	}
	if (Card.Data.Id == 0)
	{
		Card.Data.Id = CardId;
		Card.Data.Name = FString::Printf(TEXT("Unknown Card %d"), CardId);
	}
	if (EffectRuntime)
	{
		EffectRuntime->GetExtraAttributes(CardId, Card.ExtraAttributes);
	}
	return Card;
}

void FDuelEngine::SetupSide(EDuelOwner Side, const FString& DeckId)
{
	FDuelSide& State = SideRef(Side);
	State = FDuelSide();
	State.Owner = Side;
	State.Name = Side == EDuelOwner::Player ? TEXT("You") : OpponentDisplayName;
	State.LP = StartingLP;
	State.Monsters.SetNum(5);
	State.Spells.SetNum(5);

	if (!Database)
	{
		Log(TEXT("Card database is not available."), TEXT("error"));
		return;
	}

	const FStarterDeckDef* Deck = Database->FindDeck(DeckId);
	if (!Deck)
	{
		Log(FString::Printf(TEXT("Deck '%s' was not found."), *DeckId), TEXT("error"));
		return;
	}

	for (int32 CardId : Deck->Cards)
	{
		State.Deck.Add(MakeCard(CardId, Side, false));
	}
	for (int32 CardId : Deck->Extra)
	{
		State.Extra.Add(MakeCard(CardId, Side, true));
	}
	State.Extra.Sort([](const FDuelCard& A, const FDuelCard& B)
	{
		return A.Data.Atk > B.Data.Atk;
	});
}

FDuelDeckValidationResult FDuelEngine::ValidateSideDeck(const FString& DeckId) const
{
	FDuelDeckValidationResult Result;
	const FStarterDeckDef* Deck = Database ? Database->FindDeck(DeckId) : nullptr;
	if (!Deck)
	{
		Result.AddError(FString::Printf(TEXT("Deck '%s' is not registered in the card database."), *DeckId));
		return Result;
	}
	return ValidateDeck(Deck->Cards, Deck->Extra);
}

void FDuelEngine::ShuffleSide(FDuelSide& Side)
{
	for (int32 I = Side.Deck.Num() - 1; I > 0; --I)
	{
		const int32 J = Random.RandRange(0, I);
		Side.Deck.Swap(I, J);
	}
}

void FDuelEngine::Start(const FString& InPlayerDeckId, const FString& InOpponentDeckId,
	const FString& InOpponentName, const FString& InOpponentCharacterId)
{
	if (bStarted)
	{
		return;
	}
	ResetDuelState();
	bStarted = true;
	PlayerDeckId = InPlayerDeckId.IsEmpty() ? TEXT("fire") : InPlayerDeckId;
	OpponentDeckId = InOpponentDeckId.IsEmpty() ? TEXT("jaden") : InOpponentDeckId;
	OpponentDisplayName = InOpponentName.IsEmpty() ? TEXT("Jaden Yuki") : InOpponentName;
	OpponentCharacterId = InOpponentCharacterId.IsEmpty() ? TEXT("jaden") : InOpponentCharacterId;
	Opponent.Name = OpponentDisplayName;

	Log(TEXT("Duel start. Both duelists draw five cards."), TEXT("turn"));
	SetupSide(EDuelOwner::Player, PlayerDeckId);
	SetupSide(EDuelOwner::Opponent, OpponentDeckId);

	// Resolve any ante selections made before the decks were built.
	if (AnteState.bEnabled)
	{
		auto FindAnteUid = [this](EDuelOwner Side, int32 CardId) -> int32
		{
			if (CardId <= 0) return 0;
			for (const FDuelCard& Card : SideRef(Side).Deck)
			{
				if (Card.Data.Id == CardId) return Card.Uid;
			}
			return 0;
		};
		AnteState.PlayerCardUid = FindAnteUid(EDuelOwner::Player, AnteState.PlayerCardId);
		AnteState.OpponentCardUid = FindAnteUid(EDuelOwner::Opponent, AnteState.OpponentCardId);
	}

	if (Player.Deck.Num() == 0 || Opponent.Deck.Num() == 0)
	{
		EndDuel(EDuelOwner::Opponent, TEXT("A deck could not be loaded."));
		return;
	}

	// D-START: fail closed on illegal decks before the first turn runs.  The
	// shipped starter decks, player decks and every registered opponent deck
	// validate against the active ruleset, so a rejection here means bad data
	// rather than a startable duel.  The side with the legal deck wins; when
	// both sides are illegal the legacy unloaded-deck convention applies
	// (opponent awarded, so no phantom player win records into story/stats).
	const FDuelDeckValidationResult PlayerValidation = ValidateSideDeck(PlayerDeckId);
	const FDuelDeckValidationResult OpponentValidation = ValidateSideDeck(OpponentDeckId);
	if (!PlayerValidation.bValid || !OpponentValidation.bValid)
	{
		TArray<FString> Problems = PlayerValidation.Errors;
		Problems.Append(OpponentValidation.Errors);
		FString JoinedErrors;
		for (const FString& Problem : Problems)
		{
			JoinedErrors += JoinedErrors.IsEmpty() ? Problem : TEXT("; ") + Problem;
		}
		Log(FString::Printf(TEXT("Deck validation failed: %s"), *JoinedErrors), TEXT("error"));
		UE_LOG(LogDuelAcademyIsland, Warning, TEXT("[Duel] Deck validation failed ('%s' vs '%s'): %s"),
			*PlayerDeckId, *OpponentDeckId, *JoinedErrors);
		EndDuel(PlayerValidation.bValid ? EDuelOwner::Player : EDuelOwner::Opponent,
			TEXT("A deck failed validation."));
		return;
	}

	ShuffleSide(Player);
	ShuffleSide(Opponent);
	Draw(EDuelOwner::Player, 5, true);
	Draw(EDuelOwner::Opponent, 5, true);
	if (EffectRuntime && !bWinnerSet)
	{
		EffectRuntime->OnDuelStart();
	}
	if (bWinnerSet)
	{
		return;
	}
	if (FirstTurn == EDuelFirstTurn::CoinToss)
	{
		FirstSide = Random.RandRange(0, 1) == 0 ? EDuelOwner::Player : EDuelOwner::Opponent;
		Log(FString::Printf(TEXT("Coin toss: %s %s first."), *SideRef(FirstSide).Name,
			FirstSide == EDuelOwner::Player ? TEXT("go") : TEXT("goes")), TEXT("turn"));
	}
	else
	{
		FirstSide = FirstTurn == EDuelFirstTurn::Opponent ? EDuelOwner::Opponent : EDuelOwner::Player;
	}
	StartTurn(FirstSide);
	QueueOpponentFirstTurn();
}

FString FDuelEngine::SideDoes(EDuelOwner Side, const TCHAR* Verb) const
{
	return SideRef(Side).Name + TEXT(" ") + Verb + (Side == EDuelOwner::Player ? TEXT("") : TEXT("s"));
}

void FDuelEngine::QueueOpponentFirstTurn()
{
	if (FirstSide == EDuelOwner::Opponent && !bWinnerSet)
	{
		bAiTurnPending = true;
		LastAiMessage = FString::Printf(TEXT("%s is taking their turn."), *OpponentDisplayName);
	}
}

void FDuelEngine::StartTurn(EDuelOwner Side)
{
	if (bWinnerSet)
	{
		return;
	}

	ActiveSide = Side;
	++TurnNumber;
	Phase = EDuelPhase::Main1;
	if (EffectRuntime)
	{
		// A deferred Trap response belongs to the event that raised it.
		EffectRuntime->ClearDeferredResponses();
	}

	// Puzzle/exam turn limits count player turns only, which is how the GBA
	// timed duels describe their limit.
	if (Side == EDuelOwner::Player)
	{
		++ScenarioPlayerTurns;
		if (bScenarioActive && ActiveScenario.TurnLimit > 0 && ScenarioPlayerTurns > ActiveScenario.TurnLimit)
		{
			EndDuel(EDuelOwner::Opponent, TEXT("The turn limit was reached."));
			return;
		}
		if (DuelTurnLimit > 0 && ScenarioPlayerTurns > DuelTurnLimit)
		{
			EndDuelOnLifePoints(TEXT("The turn limit was reached."));
			return;
		}
	}
	else if (bScenarioActive && ActiveScenario.TurnLimit > 0 && ScenarioPlayerTurns >= ActiveScenario.TurnLimit
		&& ActiveScenario.Objective == TEXT("win_this_turn"))
	{
		// "Win this turn" is over once the turn is: an opponent who has no card left to draw is no win.
		EndDuel(EDuelOwner::Opponent, TEXT("The turn limit was reached."));
		return;
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnTurnStart(Side);
		if (bWinnerSet)
		{
			return;
		}
	}
	// Turn-scoped flags expire when the next turn begins, even if the card that
	// created them belonged to the side that just finished.
	for (EDuelOwner Seat : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		SideRef(Seat).bBattleDamageZeroThisTurn = false;
		SideRef(Seat).DirectDamageDealt = 0;
		SideRef(Seat).BattleDamageTaken = 0;
	}
	SideRef(Side).bNormalSummoned = false;
	bBattlePhaseThisTurn = false;
	AiAttempts.Reset();

	for (FDuelCard& Monster : SideRef(Side).Monsters)
	{
		if (Monster.IsValid())
		{
			Monster.bHasAttacked = false;
			Monster.AttacksUsed = 0;
			Monster.ExtraAttacks = 0;
			Monster.EffectUsedTurn = -1;
		}
	}

	Log(FString::Printf(TEXT("%s %s turn %d."),
		*SideRef(Side).Name,
		Side == EDuelOwner::Player ? TEXT("begin") : TEXT("begins"),
		TurnNumber), TEXT("turn"));
	EmitVisual(EDuelVisualEventType::TurnStart, Side, nullptr, TurnNumber, SideRef(Side).Name);

	const bool bOpensInMainPhase = bScenarioActive && ActiveScenario.bStartInMainPhase && TurnNumber == 1;
	if (bOpensInMainPhase)
	{
		SideRef(Side).SkipDraws = 0;
	}
	else if (SideRef(Side).SkipDraws > 0)
	{
		--SideRef(Side).SkipDraws;
		Log(FString::Printf(TEXT("%s %s the Draw Phase."),
			*SideRef(Side).Name,
			Side == EDuelOwner::Player ? TEXT("skip") : TEXT("skips")), TEXT("effect"));
	}
	else
	{
		if (SideRef(Side).bDiscardHandNextDraw)
		{
			SideRef(Side).bDiscardHandNextDraw = false;
			const TArray<FDuelCard> Hand = SideRef(Side).Hand;
			for (const FDuelCard& Card : Hand)
			{
				if (!bWinnerSet) DiscardCard(Card, TEXT("Hino-Kagu-Tsuchi"));
			}
		}
		bDrawPhaseDraw = true;
		Draw(Side, 1);
		bDrawPhaseDraw = false;
		if (bWinnerSet)
		{
			return;
		}
	}

	if (!bOpensInMainPhase && SideRef(Side).SkipStandbys > 0)
	{
		--SideRef(Side).SkipStandbys;
		Log(FString::Printf(TEXT("%s the Standby Phase."), *SideDoes(Side, TEXT("skip"))), TEXT("effect"));
	}
	else if (!bOpensInMainPhase)
	{
		RunStandbyPhase(Side);
		if (bWinnerSet)
		{
			return;
		}
	}

	Phase = EDuelPhase::Main1;
	if (EffectRuntime)
	{
		EffectRuntime->OnMain(Side);
		if (bWinnerSet)
		{
			return;
		}
		EffectRuntime->RecomputeContinuous();
	}
	// Set Traps that answer the player's own Standby Phase.
	if (Side == EDuelOwner::Player) OfferOwnTurnResponses();
}

bool FDuelEngine::ConsumeSkippedTurn(EDuelOwner Side)
{
	if (bWinnerSet || SideRef(Side).SkipTurns <= 0) return false;
	--SideRef(Side).SkipTurns;
	++TurnNumber;
	Log(FString::Printf(TEXT("%s the turn."), *SideDoes(Side, TEXT("skip"))), TEXT("turn"));
	return true;
}

void FDuelEngine::RunStandbyPhase(EDuelOwner Side)
{
	FDuelSide& State = SideRef(Side);
	for (const FDuelCard& Monster : State.Monsters)
	{
		if (!Monster.IsValid() || !Monster.bFaceUp)
		{
			continue;
		}
		if (IsName(Monster, TEXT("Spirit of the Breeze")) && Monster.Position == EDuelPosition::Attack)
		{
			GainLp(Side, 1000, TEXT("Spirit of the Breeze"));
		}
		else if (IsName(Monster, TEXT("Dancing Fairy")) && Monster.Position == EDuelPosition::Defense)
		{
			GainLp(Side, 1000, TEXT("Dancing Fairy"));
		}
	}

	// Sinister Serpent returns itself from the Graveyard during any Standby
	// Phase; it does not need to be face-up on the field.
	for (int32 I = 0; I < State.Graveyard.Num(); ++I)
	{
		if (IsName(State.Graveyard[I], TEXT("Sinister Serpent")))
		{
			FDuelCard Serpent = State.Graveyard[I];
			State.Graveyard.RemoveAt(I);
			State.Hand.Add(Serpent);
			Log(FString::Printf(TEXT("%s Sinister Serpent from the Graveyard to the hand."), *SideDoes(Side, TEXT("return"))), TEXT("effect"));
			break;
		}
	}

	// Snatch Steal gives the stolen monster's owner 1000 LP in their Standby Phase.
	for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (FDuelCard& Spell : SideRef(Owner).Spells)
		{
			if (Spell.IsValid() && Spell.bFaceUp && IsName(Spell, TEXT("Snatch Steal")))
			{
				const FDuelCard* Target = FindMonster(Spell.EquippedToUid);
				if (Target && Target->Owner == Side)
				{
					GainLp(Side, 1000, TEXT("Snatch Steal"));
				}
			}
		}
	}

	// Aqua Spirit changes one opponent monster during that opponent's Standby.
	for (EDuelOwner ControllerSide : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		if (ControllerSide == Side)
		{
			continue;
		}
		const TArray<FDuelCard> Monsters = SideRef(ControllerSide).Monsters;
		for (const FDuelCard& Aqua : Monsters)
		{
			if (Aqua.IsValid() && Aqua.bFaceUp && IsName(Aqua, TEXT("Aqua Spirit"))) OfferPositionChange(Aqua, Side);
		}
	}

	if (EffectRuntime) EffectRuntime->OnStandby(Side);
}

void FDuelEngine::Draw(EDuelOwner Side, int32 Count, bool bSilent)
{
	if (bWinnerSet)
	{
		return;
	}
	if (!bSilent && !bDrawPhaseDraw && EffectRuntime && EffectRuntime->IsEffectDrawLocked(Side))
	{
		Log(FString::Printf(TEXT("%s cannot draw outside the Draw Phase."), *SideRef(Side).Name), TEXT("effect"));
		return;
	}
	FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < Count; ++I)
	{
		if (State.Deck.Num() == 0)
		{
			EndDuel(Other(Side), FString::Printf(TEXT("%s cannot draw."), *State.Name));
			return;
		}
		FDuelCard Card = State.Deck.Pop();
		State.Hand.Add(Card);
		if (Side == EDuelOwner::Player)
		{
			++ResultStats.CardsDrawn;
		}
		if (!bSilent)
		{
			Log(FString::Printf(TEXT("%s %s %s."),
				*State.Name,
				Side == EDuelOwner::Player ? TEXT("draw") : TEXT("draws"),
				Side == EDuelOwner::Player || IsHandRevealed(Side) ? *CardName(Card) : TEXT("a card")), TEXT("draw"));
		}
		EmitVisual(EDuelVisualEventType::Draw, Side, &Card, 0, CardName(Card), Side == EDuelOwner::Opponent);
		if (!bSilent && EffectRuntime)
		{
			EffectRuntime->OnDraw(Side, Card, I == 0);
			CheckWinner();
			if (bWinnerSet)
			{
				// A draw trigger may have ended the duel (for example a
				// deck-out burn); do not draw the rest of the batch.
				return;
			}
		}
	}
}

void FDuelEngine::EndTurn()
{
	if (bWinnerSet || !IsPlayerTurn() || bAwaitingDiscard || HasPendingChoice())
	{
		return;
	}
	if (Phase == EDuelPhase::Battle)
	{
		// Ending the turn from the Battle Phase still ends the Battle Phase
		// (Goblin Attack Force goes to Defense Position, battle boosts expire).
		Phase = EDuelPhase::Main2;
		if (EffectRuntime)
		{
			EffectRuntime->OnBattleEnd();
		}
		if (bWinnerSet || HasPendingChoice())
		{
			return;
		}
	}
	if (!IsMainPhase())
	{
		return;
	}
	if (Player.Hand.Num() > GetHandLimit(EDuelOwner::Player))
	{
		bAwaitingDiscard = true;
		Log(FString::Printf(TEXT("Discard %d card(s) to the 6-card hand limit."), Player.Hand.Num() - GetHandLimit(EDuelOwner::Player)), TEXT("phase"));
		return;
	}
	FinishPlayerTurn();
}

void FDuelEngine::FinishPlayerTurn()
{
	if (bWinnerSet)
	{
		return;
	}
	Phase = EDuelPhase::Main2;
	TriggerEndPhaseEffects(EDuelOwner::Player);
	if (bWinnerSet)
	{
		return;
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnEnd(EDuelOwner::Player);
		if (bWinnerSet)
		{
			return;
		}
	}
	if (!HasPendingChoice())
	{
		AiRespondWithSetCard(EDuelTimingWindow::EndPhase);
		if (bWinnerSet)
		{
			return;
		}
	}
	if (HasPendingChoiceFor(EDuelOwner::Player))
	{
		// An End-Phase effect (optional trigger) queued a player question:
		// defer the opponent handoff until it is answered instead of letting
		// the prompt settle across the opponent's whole turn.  AnswerChoice /
		// CancelChoice resume the handoff.
		bPlayerEndHandoffDeferred = true;
		return;
	}
	FinalizePlayerEndPhaseHandoff();
}

void FDuelEngine::FinalizePlayerEndPhaseHandoff()
{
	CloseTurn(EDuelOwner::Player);
	if (bWinnerSet)
	{
		return;
	}
	Log(TEXT("Your turn ends."), TEXT("phase"));
	EmitVisual(EDuelVisualEventType::PhaseChange, EDuelOwner::Player, nullptr, 0, TEXT("END PHASE"));
	if (ConsumeSkippedTurn(EDuelOwner::Opponent))
	{
		StartTurn(EDuelOwner::Player);
		LastAiMessage = TEXT("Your turn.");
		return;
	}
	bAiTurnPending = true;
	LastAiMessage = FString::Printf(TEXT("%s is taking their turn."), *OpponentDisplayName);
}

void FDuelEngine::ContinueDeferredPlayerHandoff()
{
	if (!bPlayerEndHandoffDeferred || bWinnerSet || HasPendingChoiceFor(EDuelOwner::Player))
	{
		return;
	}
	bPlayerEndHandoffDeferred = false;
	FinalizePlayerEndPhaseHandoff();
}

bool FDuelEngine::DiscardFromHand(int32 Uid, FString& OutError)
{
	if (!bAwaitingDiscard)
	{
		OutError = TEXT("No discard is pending.");
		return false;
	}
	for (int32 I = 0; I < Player.Hand.Num(); ++I)
	{
		if (Player.Hand[I].Uid == Uid)
		{
			FDuelCard Card = Player.Hand[I];
			Player.Hand.RemoveAt(I);
			{
				TGuardValue<bool> Cost(bDiscardIsCost, true);
				DiscardCard(Card, TEXT("hand limit"));
			}
			if (bWinnerSet)
			{
				return true;
			}
			if (Player.Hand.Num() <= GetHandLimit(EDuelOwner::Player))
			{
				bAwaitingDiscard = false;
				FinishPlayerTurn();
			}
			return true;
		}
	}
	OutError = TEXT("That card is not in your hand.");
	return false;
}

int32 FDuelEngine::GetDiscardCount() const
{
	return bAwaitingDiscard ? FMath::Max(0, Player.Hand.Num() - GetHandLimit(EDuelOwner::Player)) : 0;
}

void FDuelEngine::DrainOpponentChoices()
{
	while (!bWinnerSet && HasPendingChoiceFor(EDuelOwner::Opponent))
	{
		const FDuelChoiceRequest* HeadChoice = GetPendingChoice();
		if (!HeadChoice || HeadChoice->Side != EDuelOwner::Opponent)
		{
			break;
		}
		FString ChoiceError;
		if (!AutoAnswerPendingChoice(&ChoiceError))
		{
			break;
		}
	}
}

void FDuelEngine::RunOpponentTurn()
{
	if (!bAiTurnPending || bWinnerSet || bAiRunning)
	{
		return;
	}
	if (!HasPendingChoiceFor(EDuelOwner::Player))
	{
		RunDeferredContinuations();
	}
	if (bWinnerSet || HasPendingChoiceFor(EDuelOwner::Player) || DeferredContinuations.Num() > 0)
	{
		// The opponent's turn is suspended behind a player question; it
		// resumes from AiTurnStage once the question is answered.
		return;
	}
	bAiTurnPending = false;
	bAiRunning = true;
	if (AiTurnStage == EAiTurnStage::Idle)
	{
		const bool bTurnAlreadyStarted = ActiveSide == EDuelOwner::Opponent
			&& Phase == EDuelPhase::Main1 && TurnNumber > 0;
		AiTurnStage = bTurnAlreadyStarted ? EAiTurnStage::Main : EAiTurnStage::Begin;
		AiStepRepeats = 0;
	}

	bool bSuspended = false;
	while (!bWinnerSet && AiTurnStage != EAiTurnStage::Idle)
	{
		DrainOpponentChoices();
		if (bWinnerSet)
		{
			break;
		}
		if (HasPendingChoiceFor(EDuelOwner::Player) || DeferredContinuations.Num() > 0)
		{
			bSuspended = true;
			break;
		}

		switch (AiTurnStage)
		{
		case EAiTurnStage::Begin:
			AiTurnStage = EAiTurnStage::Main;
				StartTurn(EDuelOwner::Opponent);
			break;

		case EAiTurnStage::Main:
		case EAiTurnStage::Main2:
			// One action per pass.  Deferred event Traps raised by a nested
			// effect are offered before the opponent moves on.  The repeat
			// limit is a safety valve against an endless loop of ideas.
			if (++AiStepRepeats > 48 || (!AiTakeMainAction() && !OfferDeferredScriptResponses()))
			{
				AiStepRepeats = 0;
				if (AiTurnStage == EAiTurnStage::Main2 || !AiWantsBattlePhase())
				{
					AiTurnStage = EAiTurnStage::EndPhase;
				}
				else
				{
					AiTurnStage = EAiTurnStage::BattleStart;
				}
			}
			else if (!bWinnerSet && !HasPendingChoiceFor(EDuelOwner::Player) && DeferredContinuations.Num() == 0)
			{
				OfferDeferredScriptResponses();
			}
			break;

		case EAiTurnStage::BattleStart:
			AiTurnStage = EAiTurnStage::Battle;
			Phase = EDuelPhase::Battle;
			bBattlePhaseThisTurn = true;
			Log(FString::Printf(TEXT("%s enters the Battle Phase."), *OpponentDisplayName), TEXT("phase"));
			EmitVisual(EDuelVisualEventType::PhaseChange, EDuelOwner::Opponent, nullptr, 0, TEXT("BATTLE PHASE"));
			if (EffectRuntime)
			{
				EffectRuntime->OnBattleStart(EDuelOwner::Opponent);
			}
			if (!bWinnerSet && !HasPendingChoiceFor(EDuelOwner::Player))
			{
				OpenPhaseResponseWindow(EDuelTimingWindow::Battle,
					FString::Printf(TEXT("%s enters the Battle Phase."), *OpponentDisplayName));
			}
			break;

		case EAiTurnStage::Battle:
			AiPlayBattlePhase();
			if (!bWinnerSet && !HasPendingChoiceFor(EDuelOwner::Player) && DeferredContinuations.Num() == 0
				&& !OfferDeferredScriptResponses())
			{
				AiTurnStage = EAiTurnStage::BattleEnd;
				AiStepRepeats = 0;
			}
			else if (++AiStepRepeats > 48)
			{
				AiTurnStage = EAiTurnStage::BattleEnd;
				AiStepRepeats = 0;
			}
			break;

		case EAiTurnStage::BattleEnd:
			AiTurnStage = EAiTurnStage::Main2;
			AiStepRepeats = 0;
			Phase = EDuelPhase::Main2;
			if (EffectRuntime)
			{
				// The player's EndBattlePhase fires this; the AI's Battle Phase
				// must end the same way so defense_at_end cards flip at the
				// AI's turn end instead of one turn late.
				EffectRuntime->OnBattleEnd();
			}
			break;

		case EAiTurnStage::EndPhase:
			AiTurnStage = EAiTurnStage::EndWindow;
			AiDiscardToLimit();
			if (bWinnerSet)
			{
				break;
			}
			EmitVisual(EDuelVisualEventType::PhaseChange, EDuelOwner::Opponent, nullptr, 0, TEXT("END PHASE"));
			TriggerEndPhaseEffects(EDuelOwner::Opponent);
			if (EffectRuntime && !bWinnerSet)
			{
				EffectRuntime->OnEnd(EDuelOwner::Opponent);
			}
			break;

		case EAiTurnStage::EndWindow:
			AiTurnStage = EAiTurnStage::Handoff;
			OpenPhaseResponseWindow(EDuelTimingWindow::EndPhase,
				FString::Printf(TEXT("%s's End Phase."), *OpponentDisplayName));
			break;

		case EAiTurnStage::Handoff:
			AiTurnStage = EAiTurnStage::Idle;
			CloseTurn(EDuelOwner::Opponent);
			if (bWinnerSet)
			{
				break;
			}
			Log(FString::Printf(TEXT("%s ends their turn."), *OpponentDisplayName), TEXT("phase"));
			if (ConsumeSkippedTurn(EDuelOwner::Player)) AiTurnStage = EAiTurnStage::Begin;
			else StartTurn(EDuelOwner::Player);
			break;

		default:
			AiTurnStage = EAiTurnStage::Idle;
			break;
		}
	}
	DrainOpponentChoices();
	bAiRunning = false;
	if (bWinnerSet)
	{
		AiTurnStage = EAiTurnStage::Idle;
		return;
	}
	if (bSuspended)
	{
		// Keep the turn queued: the host calls RunOpponentTurn again and it
		// returns immediately until the player has answered.
		bAiTurnPending = true;
		LastAiMessage = TEXT("Waiting for your response.");
		return;
	}
	LastAiMessage = TEXT("Your turn.");
}

void FDuelEngine::BeginNextTurn()
{
	StartTurn(ConsumeSkippedTurn(Other(ActiveSide)) ? ActiveSide : Other(ActiveSide));
}

void FDuelEngine::EndDuel(EDuelOwner WinnerSide, const FString& Reason)
{
	if (bWinnerSet)
	{
		return;
	}
	bWinnerSet = true;
	bDraw = false;
	Winner = WinnerSide;
	Phase = EDuelPhase::Over;
	Log(FString::Printf(TEXT("%s %s! %s"), *SideRef(WinnerSide).Name,
		WinnerSide == EDuelOwner::Player ? TEXT("win") : TEXT("wins"), *Reason), TEXT("win"));
	EmitVisual(EDuelVisualEventType::Win, WinnerSide, nullptr, 0, Reason);
	LastAiMessage = FString::Printf(TEXT("%s %s."), *SideRef(WinnerSide).Name,
		WinnerSide == EDuelOwner::Player ? TEXT("win") : TEXT("wins"));
	ResultStats.EndReason = Reason;
	FinalizeResultStats();
	ResolveAnteOnDuelEnd();
	FinishDuelBookkeeping();
}

void FDuelEngine::EndDuelAsDraw(const FString& Reason)
{
	if (bWinnerSet)
	{
		return;
	}
	bWinnerSet = true;
	bDraw = true;
	// Winner has no meaning for a draw.  Keep the conservative opponent value
	// that the legacy double-KO path used so consumers that only look at
	// GetWinner() cannot award the player a win before they adopt IsDraw().
	Winner = EDuelOwner::Opponent;
	Phase = EDuelPhase::Over;
	Log(FString::Printf(TEXT("The duel ends in a draw! %s"), *Reason), TEXT("win"));
	// A Win visual event deliberately drives the HUD's result cut-in; the HUD
	// reads ResultStats.bDraw (finalized below, before the event is consumed)
	// to render it as a draw instead of win/loss.
	EmitVisual(EDuelVisualEventType::Win, EDuelOwner::Player, nullptr, 0, TEXT("DRAW"));
	LastAiMessage = TEXT("The duel ended in a draw.");
	ResultStats.EndReason = Reason;
	FinalizeResultStats();
	ResolveAnteOnDuelEnd();
	FinishDuelBookkeeping();
}

void FDuelEngine::EndDuelOnLifePoints(const FString& Reason)
{
	if (Player.LP == Opponent.LP)
	{
		EndDuelAsDraw(Reason);
		return;
	}
	EndDuel(Player.LP > Opponent.LP ? EDuelOwner::Player : EDuelOwner::Opponent, Reason);
}

void FDuelEngine::FinishDuelBookkeeping()
{
	bAwaitingDiscard = false;
	bAiTurnPending = false;
	AiTurnStage = EAiTurnStage::Idle;
	DeferredContinuations.Reset();
	if (EffectRuntime)
	{
		EffectRuntime->ClearDeferredResponses();
	}
	ClearPendingChoices();
	ClearChain();
}

void FDuelEngine::CheckWinner()
{
	if (bWinnerSet)
	{
		return;
	}
	if (bScenarioActive)
	{
		CheckScenarioCompletion();
		if (bWinnerSet)
		{
			return;
		}
	}
	const bool bPlayerExodia = HasExodia(EDuelOwner::Player);
	if (bPlayerExodia != HasExodia(EDuelOwner::Opponent))
	{
		EndDuel(bPlayerExodia ? EDuelOwner::Player : EDuelOwner::Opponent, TEXT("Exodia the Forbidden One is complete!"));
		return;
	}
	if (Player.LP <= 0 && Opponent.LP <= 0)
	{
		EndDuelAsDraw(TEXT("Both duelists reached 0 Life Points."));
	}
	else if (Player.LP <= 0)
	{
		EndDuel(EDuelOwner::Opponent, TEXT("Your Life Points reached 0."));
	}
	else if (Opponent.LP <= 0)
	{
		EndDuel(EDuelOwner::Player, FString::Printf(TEXT("%s's Life Points reached 0."), *OpponentDisplayName));
	}
}

// ---------------------------------------------------------------------------
// State helpers
// ---------------------------------------------------------------------------

const FDuelSide& FDuelEngine::GetSide(EDuelOwner Side) const
{
	return Side == EDuelOwner::Player ? Player : Opponent;
}

FDuelSide& FDuelEngine::GetSideMutable(EDuelOwner Side)
{
	return SideRef(Side);
}

FDuelSide& FDuelEngine::SideRef(EDuelOwner Side)
{
	return Side == EDuelOwner::Player ? Player : Opponent;
}

const FDuelSide& FDuelEngine::SideRef(EDuelOwner Side) const
{
	return Side == EDuelOwner::Player ? Player : Opponent;
}

EDuelOwner FDuelEngine::Other(EDuelOwner Side) const
{
	return Side == EDuelOwner::Player ? EDuelOwner::Opponent : EDuelOwner::Player;
}

FString FDuelEngine::SideName(EDuelOwner Side) const
{
	return Side == EDuelOwner::Player ? TEXT("You") : OpponentDisplayName;
}

FString FDuelEngine::Verb(EDuelOwner Side, const TCHAR* ThirdPerson, const TCHAR* SecondPerson) const
{
	return Side == EDuelOwner::Player ? SecondPerson : ThirdPerson;
}

bool FDuelEngine::IsMainPhase() const
{
	return Phase == EDuelPhase::Main1 || Phase == EDuelPhase::Main2;
}

bool FDuelEngine::CanPlayerAct() const
{
	return !bWinnerSet && ActiveSide == EDuelOwner::Player && !bAwaitingDiscard && !bAiTurnPending
		&& !HasPendingChoice();
}

FString FDuelEngine::GetWinnerName() const
{
	return bWinnerSet && !bDraw ? SideRef(Winner).Name : FString();
}

FString FDuelEngine::GetPhaseLabel() const
{
	switch (Phase)
	{
	case EDuelPhase::Main1: return TEXT("MAIN PHASE 1");
	case EDuelPhase::Battle: return TEXT("BATTLE PHASE");
	case EDuelPhase::Main2: return TEXT("MAIN PHASE 2");
	case EDuelPhase::Over: return TEXT("DUEL OVER");
	default: return FString();
	}
}

bool FDuelEngine::RemoveFromZone(FDuelCard& OutCard, int32 Uid)
{
	if (Uid <= 0)
	{
		return false;
	}

	auto RemoveFromArray = [Uid, &OutCard](TArray<FDuelCard>& Array) -> bool
	{
		for (int32 I = 0; I < Array.Num(); ++I)
		{
			if (Array[I].Uid == Uid)
			{
				OutCard = Array[I];
				Array.RemoveAt(I);
				return true;
			}
		}
		return false;
	};

	auto RemoveFromSlots = [Uid, &OutCard](TArray<FDuelCard>& Slots) -> bool
	{
		for (FDuelCard& Slot : Slots)
		{
			if (Slot.Uid == Uid)
			{
				OutCard = Slot;
				Slot = FDuelCard();
				return true;
			}
		}
		return false;
	};

	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		FDuelSide& State = SideRef(Side);
		auto Left = [this, &OutCard](EDuelZone Zone)
		{
			OutCard.LastZone = Zone;
			OutCard.bBanishOnLeave = Zone == EDuelZone::Monster && EffectRuntime && EffectRuntime->IsBanishedOnLeaving(OutCard.Uid);
			RestorePrintedData(OutCard);
			OutCard.SummonedBy.Empty();
			OutCard.BattleDestroyedTurn = -1;
			OutCard.bFusionMaterial = false;
			return true;
		};
		if (RemoveFromSlots(State.Monsters)) return Left(EDuelZone::Monster);
		if (RemoveFromSlots(State.Spells)) return Left(EDuelZone::SpellTrap);
		if (State.Field.Uid == Uid)
		{
			OutCard = State.Field;
			State.Field = FDuelCard();
			return Left(EDuelZone::Field);
		}
		if (RemoveFromArray(State.Hand)) return Left(EDuelZone::Hand);
		if (RemoveFromArray(State.Deck)) return Left(EDuelZone::Deck);
		if (RemoveFromArray(State.Graveyard)) return Left(EDuelZone::Graveyard);
		if (RemoveFromArray(State.Banished)) return Left(EDuelZone::Banished);
		if (RemoveFromArray(State.Extra)) return Left(EDuelZone::Extra);
	}
	return false;
}

void FDuelEngine::RestorePrintedData(FDuelCard& Card) const
{
	Card.RestoreIdentity();
	if (Card.bAlteredData)
	{
		const FCardRecord* Record = Database ? Database->FindCard(Card.Data.Id) : nullptr;
		if (Record) Card.Data = *Record;
		Card.bAlteredData = false;
		Card.bCannotAttack = false;
	}
}

void FDuelEngine::KeepAlteredData(FDuelCard& Card, const FDuelCard& Before) const
{
	Card.SummonedBy = Before.SummonedBy;
	if (!Before.bAlteredData) return;
	FDuelCard Stats = Before;
	Stats.RestoreIdentity();
	Card.Data = Stats.Data;
	Card.bAlteredData = true;
	Card.bCannotAttack = Before.bCannotAttack;
}

bool FDuelEngine::PlaceMonster(EDuelOwner Side, FDuelCard Card, bool bFaceUp, EDuelPosition Position, int32 Zone)
{
	FDuelSide& State = SideRef(Side);
	int32 Index = Zone;
	if (Index < 0 || Index >= State.Monsters.Num() || State.Monsters[Index].IsValid() || IsZoneLocked(Side, Index))
	{
		Index = EmptyMonsterZone(Side);
	}
	if (Index == INDEX_NONE)
	{
		return false;
	}
	Card.Controller = Side;
	Card.bFaceUp = bFaceUp;
	Card.Position = Position;
	Card.SummonedTurn = TurnNumber;
	Card.SetTurn = bFaceUp ? -1 : TurnNumber;
	Card.bHasAttacked = false;
	Card.AttacksUsed = 0;
	State.Monsters[Index] = Card;
	if (EffectRuntime)
	{
		EffectRuntime->RecomputeContinuous();
	}
	return true;
}

bool FDuelEngine::PlaceSpellTrap(EDuelOwner Side, FDuelCard Card, bool bFaceUp, bool bFieldZone)
{
	FDuelSide& State = SideRef(Side);
	Card.Controller = Side;
	Card.bFaceUp = bFaceUp;
	Card.Position = EDuelPosition::Attack;
	Card.SetTurn = bFaceUp ? -1 : TurnNumber;

	if (bFieldZone)
	{
		// Only one Field Spell can be active. Replacing it sends the old card to
		// the Graveyard regardless of which side played it.
		for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			FDuelSide& OwnerSide = SideRef(Owner);
			if (OwnerSide.Field.IsValid())
			{
				FDuelCard OldField = OwnerSide.Field;
				OwnerSide.Field = FDuelCard();
				MoveToGrave(OldField, TEXT("field spell replaced"), true);
			}
		}
		State.Field = Card;
		if (EffectRuntime)
		{
			EffectRuntime->RecomputeContinuous();
		}
		return true;
	}

	const int32 Index = EmptySpellZone(Side);
	if (Index == INDEX_NONE)
	{
		return false;
	}
	State.Spells[Index] = Card;
	if (EffectRuntime)
	{
		EffectRuntime->RecomputeContinuous();
	}
	return true;
}

void FDuelEngine::MoveToGrave(FDuelCard Card, const FString& Reason, bool bFromField)
{
	if (EffectRuntime && (EffectRuntime->IsGraveyardSealed() || Card.bBanishOnLeave) && !Card.bToken)
	{
		MoveToBanished(Card);
		return;
	}
	const FDuelCard Placed = MoveToGraveRaw(Card);
	if (EffectRuntime && !Card.bToken)
	{
		// The authoritative Graveyard move owns the single notification.  Call
		// sites must not fire OnSentToGraveyard themselves.
		EffectRuntime->OnSentToGraveyard(Placed, bFromField,
			Reason.IsEmpty() ? TEXT("move") : Reason);
	}
	// Tributed or sent, not only destroyed.
	if (bFromField && Card.bFaceUp && Card.IsMonster()) DrawForPoisonDrawFrog(Card);
}

FDuelCard FDuelEngine::MoveToGraveRaw(FDuelCard Card)
{
	Card.Controller = Card.Owner;
	Card.bFaceUp = true;
	Card.Position = EDuelPosition::Attack;
	Card.EquippedToUid = 0;
	Card.TiedToUid = 0;
	Card.Counters = 0;
	Card.AtkBonus = 0;
	if (!Card.bToken)
	{
		SideRef(Card.Owner).Graveyard.Add(Card);
	}
	if (EffectRuntime)
	{
		EffectRuntime->RecomputeContinuous();
	}
	return Card;
}

void FDuelEngine::NormalizeOutbound(FDuelCard& Card, bool bFaceUp)
{
	// Shared outbound normalization for cards that leave any zone for the
	// hand, Banished pile or a Deck: return control to the owner, reset
	// equip/tie/counter state and pick the requested face state.
	Card.Controller = Card.Owner;
	Card.bFaceUp = bFaceUp;
	Card.Position = EDuelPosition::Attack;
	Card.EquippedToUid = 0;
	Card.TiedToUid = 0;
	Card.Counters = 0;
	Card.AtkBonus = 0;
}

void FDuelEngine::MoveToHand(FDuelCard Card)
{
	if (Card.bBanishOnLeave)
	{
		MoveToBanished(Card);
		return;
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnCardLeftField(Card);
	}
	if (Card.bToken)
	{
		return;
	}
	const bool bSecret = IsSecretCard(Card);
	const FString ShownName = PublicCardName(Card);
	NormalizeOutbound(Card, true);
	Card.bSpecialSummoned = false;
	EmitVisual(EDuelVisualEventType::Return, Card.Owner, &Card, 0, ShownName, bSecret);
	SideRef(Card.Owner).Hand.Add(Card);
}

void FDuelEngine::MoveToBanished(FDuelCard Card)
{
	Card.bBanishOnLeave = false;
	if (EffectRuntime)
	{
		EffectRuntime->OnCardLeftField(Card);
	}
	if (Card.bToken)
	{
		return;
	}
	NormalizeOutbound(Card, true);
	EmitVisual(EDuelVisualEventType::Banish, Card.Owner, &Card, 0, CardName(Card));
	SideRef(Card.Owner).Banished.Add(Card);
	if (EffectRuntime)
	{
		EffectRuntime->OnBanished(Card);
	}
}

void FDuelEngine::MoveToDeckBottom(FDuelCard Card)
{
	if (Card.bBanishOnLeave)
	{
		MoveToBanished(Card);
		return;
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnCardLeftField(Card);
	}
	if (Card.bToken)
	{
		return;
	}
	const bool bSecret = IsSecretCard(Card) || IsFromHiddenHand(Card);
	NormalizeOutbound(Card, false);
	if (Card.bExtra || Card.IsFusion())
	{
		// Fusion/Extra Deck monsters never enter the Main Deck.
		Card.bExtra = true;
		EmitVisual(EDuelVisualEventType::Return, Card.Owner, &Card, 0, TEXT("EXTRA DECK"));
		SideRef(Card.Owner).Extra.Add(Card);
		return;
	}
	EmitVisual(EDuelVisualEventType::Return, Card.Owner, &Card, 0, TEXT("DECK BOTTOM"), bSecret);
	SideRef(Card.Owner).Deck.Insert(Card, 0);
}

void FDuelEngine::MoveToDeckTop(FDuelCard Card)
{
	if (Card.bBanishOnLeave)
	{
		MoveToBanished(Card);
		return;
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnCardLeftField(Card);
	}
	if (Card.bToken)
	{
		return;
	}
	const bool bSecret = IsSecretCard(Card) || IsFromHiddenHand(Card);
	NormalizeOutbound(Card, false);
	if (Card.bExtra || Card.IsFusion())
	{
		Card.bExtra = true;
		EmitVisual(EDuelVisualEventType::Return, Card.Owner, &Card, 0, TEXT("EXTRA DECK"));
		SideRef(Card.Owner).Extra.Add(Card);
		return;
	}
	EmitVisual(EDuelVisualEventType::Return, Card.Owner, &Card, 0, TEXT("DECK TOP"), bSecret);
	// Draw() uses Pop(), so the last array element is the top of the Deck.
	SideRef(Card.Owner).Deck.Add(Card);
}

void FDuelEngine::RemoveFromGrave(EDuelOwner Side, int32 Uid)
{
	FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < State.Graveyard.Num(); ++I)
	{
		if (State.Graveyard[I].Uid == Uid)
		{
			State.Graveyard.RemoveAt(I);
			return;
		}
	}
}

void FDuelEngine::DiscardCard(FDuelCard Card, const FString& Reason)
{
	if (Card.Owner == EDuelOwner::Player)
	{
		++ResultStats.CardsDiscarded;
	}
	FDuelCard* Found = FindCard(Card.Uid);
	FDuelCard Discarded = Found ? *Found : Card;
	EmitVisual(EDuelVisualEventType::Discard, Discarded.Owner, &Discarded, 0,
		Reason.IsEmpty() ? CardName(Discarded) : Reason);
	const FString MoveReason = Reason.IsEmpty() ? TEXT("discard") : Reason;
	if (Found)
	{
		FDuelCard Copy;
		if (RemoveFromZone(Copy, Card.Uid))
		{
			MoveToGrave(Copy, MoveReason, false);
		}
	}
	else
	{
		MoveToGrave(Card, MoveReason, false);
	}
	if (!Reason.IsEmpty())
	{
		Log(FString::Printf(TEXT("%s is discarded (%s)."), *CardName(Card), *Reason), TEXT("discard"));
	}
}

void FDuelEngine::Mill(EDuelOwner Side, int32 Count)
{
	FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < Count && State.Deck.Num() > 0; ++I)
	{
		FDuelCard Card = State.Deck.Pop();
		EmitVisual(EDuelVisualEventType::Mill, Side, &Card, 0, CardName(Card));
		MoveToGrave(Card, TEXT("mill"), false);
		if (bWinnerSet)
		{
			// A Graveyard trigger can end the duel mid-mill; do not continue
			// moving the rest of the Deck after the result is final.
			return;
		}
	}
}

void FDuelEngine::BanishTop(EDuelOwner Side, int32 Count)
{
	FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < Count && State.Deck.Num() > 0; ++I)
	{
		MoveToBanished(State.Deck.Pop());
	}
}

int32 FDuelEngine::EmptyMonsterZone(EDuelOwner Side) const
{
	const FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < State.Monsters.Num(); ++I)
	{
		if (!State.Monsters[I].IsValid() && !IsZoneLocked(Side, I))
		{
			return I;
		}
	}
	return INDEX_NONE;
}

int32 FDuelEngine::EmptySpellZone(EDuelOwner Side) const
{
	const FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < State.Spells.Num(); ++I)
	{
		if (!State.Spells[I].IsValid())
		{
			return I;
		}
	}
	return INDEX_NONE;
}

bool FDuelEngine::IsZoneLocked(EDuelOwner Side, int32 Zone) const
{
	const TArray<int32>& Locks = SideRef(Side).ZoneLocks;
	const int32 SourceUid = Locks.IsValidIndex(Zone) ? Locks[Zone] : 0;
	if (SourceUid == 0) return false;
	const FDuelCard* Source = FindMonster(SourceUid);
	if (!Source) Source = FindSpellTrap(SourceUid);
	return Source && Source->bFaceUp;
}

void FDuelEngine::LockZone(EDuelOwner Side, int32 Zone, int32 SourceUid)
{
	FDuelSide& State = SideRef(Side);
	if (State.ZoneLocks.Num() == 0) State.ZoneLocks.SetNum(State.Monsters.Num());
	if (State.ZoneLocks.IsValidIndex(Zone)) State.ZoneLocks[Zone] = SourceUid;
}

bool FDuelEngine::IsTributeLocked() const
{
	return EffectRuntime && EffectRuntime->IsTributeLocked();
}

bool FDuelEngine::IsHandRevealed(EDuelOwner Side) const
{
	return EffectRuntime && EffectRuntime->IsHandRevealed(Side);
}

bool FDuelEngine::MustSetFaceUp() const
{
	return EffectRuntime && EffectRuntime->IsFaceDownSetLocked();
}

bool FDuelEngine::IsSetTooRecently(const FDuelCard& Card) const
{
	return Card.SetTurn >= TurnNumber && (!Card.IsSpell() || Card.Data.Subtype == TEXT("Quick-Play"))
		&& !(Card.IsTrap() && EffectRuntime && EffectRuntime->CanUseFreshTraps(Card.Controller));
}

int32 FDuelEngine::CountTributes(EDuelOwner Side) const
{
	if (IsTributeLocked()) return 0;
	int32 Count = 0;
	for (const FDuelCard& Card : SideRef(Side).Monsters)
	{
		if (Card.IsValid() && !Card.bNoTributeSummon) ++Count;
	}
	return Count;
}

int32 FDuelEngine::CountMonsters(EDuelOwner Side) const
{
	int32 Count = 0;
	for (const FDuelCard& Card : SideRef(Side).Monsters)
	{
		if (Card.IsValid())
		{
			++Count;
		}
	}
	return Count;
}

int32 FDuelEngine::CountSpells(EDuelOwner Side) const
{
	int32 Count = 0;
	for (const FDuelCard& Card : SideRef(Side).Spells)
	{
		if (Card.IsValid())
		{
			++Count;
		}
	}
	if (SideRef(Side).Field.IsValid())
	{
		++Count;
	}
	return Count;
}

TArray<FDuelCard*> FDuelEngine::OwnMonsters(EDuelOwner Side)
{
	TArray<FDuelCard*> Result;
	for (FDuelCard& Card : SideRef(Side).Monsters)
	{
		if (Card.IsValid())
		{
			Result.Add(&Card);
		}
	}
	return Result;
}

TArray<FDuelCard*> FDuelEngine::FaceUpMonsters(EDuelOwner Side)
{
	TArray<FDuelCard*> Result;
	for (FDuelCard& Card : SideRef(Side).Monsters)
	{
		if (Card.IsValid() && Card.bFaceUp)
		{
			Result.Add(&Card);
		}
	}
	return Result;
}

FDuelCard* FDuelEngine::ChooseMonster(EDuelOwner Side, TFunctionRef<bool(const FDuelCard&)> Predicate, bool bStrongest)
{
	FDuelCard* Best = nullptr;
	int32 BestAtk = bStrongest ? TNumericLimits<int32>::Lowest() : TNumericLimits<int32>::Max();
	for (FDuelCard& Card : SideRef(Side).Monsters)
	{
		if (!Card.IsValid() || !Predicate(Card))
		{
			continue;
		}
		const int32 Value = GetAtk(Card);
		if ((bStrongest && Value > BestAtk) || (!bStrongest && Value < BestAtk))
		{
			Best = &Card;
			BestAtk = Value;
		}
	}
	return Best;
}

FDuelCard* FDuelEngine::FindCard(int32 Uid)
{
	if (Uid <= 0)
	{
		return nullptr;
	}
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		FDuelSide& State = SideRef(Side);
		for (FDuelCard& Card : State.Monsters) if (Card.Uid == Uid) return &Card;
		for (FDuelCard& Card : State.Spells) if (Card.Uid == Uid) return &Card;
		if (State.Field.Uid == Uid) return &State.Field;
		for (FDuelCard& Card : State.Hand) if (Card.Uid == Uid) return &Card;
		for (FDuelCard& Card : State.Deck) if (Card.Uid == Uid) return &Card;
		for (FDuelCard& Card : State.Graveyard) if (Card.Uid == Uid) return &Card;
		for (FDuelCard& Card : State.Banished) if (Card.Uid == Uid) return &Card;
		for (FDuelCard& Card : State.Extra) if (Card.Uid == Uid) return &Card;
	}
	return nullptr;
}

const FDuelCard* FDuelEngine::FindCard(int32 Uid) const
{
	return const_cast<FDuelEngine*>(this)->FindCard(Uid);
}

FDuelCard* FDuelEngine::FindMonster(int32 Uid)
{
	if (Uid <= 0)
	{
		return nullptr;
	}
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (FDuelCard& Card : SideRef(Side).Monsters)
		{
			if (Card.Uid == Uid)
			{
				return &Card;
			}
		}
	}
	return nullptr;
}

const FDuelCard* FDuelEngine::FindMonster(int32 Uid) const
{
	return const_cast<FDuelEngine*>(this)->FindMonster(Uid);
}

int32 FDuelEngine::FindMonsterZone(EDuelOwner Side, int32 Uid) const
{
	if (Uid <= 0)
	{
		return INDEX_NONE;
	}
	const FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < State.Monsters.Num(); ++I)
	{
		if (State.Monsters[I].IsValid() && State.Monsters[I].Uid == Uid)
		{
			return I;
		}
	}
	return INDEX_NONE;
}

int32 FDuelEngine::FindSpellZone(EDuelOwner Side, int32 Uid) const
{
	if (Uid <= 0)
	{
		return INDEX_NONE;
	}
	const FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < State.Spells.Num(); ++I)
	{
		if (State.Spells[I].IsValid() && State.Spells[I].Uid == Uid)
		{
			return I;
		}
	}
	return INDEX_NONE;
}

FDuelCard* FDuelEngine::FindSpellTrap(int32 Uid)
{
	if (Uid <= 0)
	{
		return nullptr;
	}
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		FDuelSide& State = SideRef(Side);
		for (FDuelCard& Card : State.Spells)
		{
			if (Card.Uid == Uid)
			{
				return &Card;
			}
		}
		if (State.Field.Uid == Uid)
		{
			return &State.Field;
		}
	}
	return nullptr;
}

const FDuelCard* FDuelEngine::FindSpellTrap(int32 Uid) const
{
	return const_cast<FDuelEngine*>(this)->FindSpellTrap(Uid);
}

FDuelCard* FDuelEngine::FindMonsterByName(EDuelOwner Side, const FString& Name)
{
	for (FDuelCard& Card : SideRef(Side).Monsters)
	{
		if (Card.IsValid() && Card.Data.Name == Name)
		{
			return &Card;
		}
	}
	return nullptr;
}

FDuelCard* FDuelEngine::FindMonsterInHand(EDuelOwner Side, const FString& Name)
{
	for (FDuelCard& Card : SideRef(Side).Hand)
	{
		if (Card.IsMonster() && Card.Data.Name == Name)
		{
			return &Card;
		}
	}
	return nullptr;
}

FDuelCard* FDuelEngine::FindCardInDeck(EDuelOwner Side, const FString& Name)
{
	for (FDuelCard& Card : SideRef(Side).Deck)
	{
		if (Card.Data.Name == Name)
		{
			return &Card;
		}
	}
	return nullptr;
}

FDuelCard* FDuelEngine::FindMonsterInDeck(EDuelOwner Side, TFunctionRef<bool(const FDuelCard&)> Predicate)
{
	for (FDuelCard& Card : SideRef(Side).Deck)
	{
		if (Card.IsMonster() && Predicate(Card))
		{
			return &Card;
		}
	}
	return nullptr;
}

FString FDuelEngine::CardName(const FDuelCard& Card) const
{
	return Card.Data.Name;
}

bool FDuelEngine::IsSecretCard(const FDuelCard& Card)
{
	return Card.Controller == EDuelOwner::Opponent && !Card.bFaceUp;
}

bool FDuelEngine::IsFromHiddenHand(const FDuelCard& Card) const
{
	return Card.Controller == EDuelOwner::Opponent && Card.LastZone == EDuelZone::Hand && !IsHandRevealed(EDuelOwner::Opponent);
}

FString FDuelEngine::PublicCardName(const FDuelCard& Card) const
{
	return !IsSecretCard(Card) ? CardName(Card) : FString(Card.IsMonster() ? TEXT("a Set monster") : TEXT("a Set card"));
}

bool FDuelEngine::IsName(const FDuelCard& Card, const TCHAR* Name) const
{
	return Card.Data.Name.Equals(Name, ESearchCase::IgnoreCase);
}

bool FDuelEngine::IsHarpieLady(const FDuelCard& Card) const
{
	return IsName(Card, TEXT("Harpie Lady")) || IsName(Card, TEXT("Cyber Harpie Lady"));
}

bool FDuelEngine::IsElementalHero(const FDuelCard& Card) const
{
	return Card.Data.Name.Contains(TEXT("Elemental Hero"));
}

bool FDuelEngine::IsDragon(const FDuelCard& Card) const
{
	return Card.Data.MonsterType.Equals(TEXT("Dragon"), ESearchCase::IgnoreCase);
}

bool FDuelEngine::IsWarrior(const FDuelCard& Card) const
{
	return Card.Data.MonsterType.Equals(TEXT("Warrior"), ESearchCase::IgnoreCase);
}

bool FDuelEngine::CanBeSpecialSummonedByEffect(const FDuelCard& Card) const
{
	if (EffectRuntime && EffectRuntime->IsSummonLocked(Card.Controller, true))
	{
		return false;
	}
	// These cards name the exact Summon that may bring them out and cannot be
	// revived or cheated onto the field by generic effects such as Premature
	// Burial, Call of the Haunted or A Hero Emerges. Their dedicated summon
	// paths call PlaceMonster/OnSummon directly.
	const FSummonRules& Rules = GetSummonRules(Card);
	if (Rules.bNotFromGraveyard)
	{
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			if (GetSide(Side).Graveyard.ContainsByPredicate([&Card](const FDuelCard& C) { return C.Uid == Card.Uid; })) return false;
		}
	}
	return !Card.IsRitual() && !NormalSummonLockedNames().Contains(Card.Data.Name) && !Rules.bNoSpecialSummon
		&& (!Rules.bNeedsToonWorld || HasFaceUpCard(Card.Owner, TEXT("Toon World")));
}

const FDuelEngine::FSummonRules& FDuelEngine::GetSummonRules(const FDuelCard& Card) const
{
	if (const FSummonRules* Known = SummonRulesCache.Find(Card.Data.Id))
	{
		return *Known;
	}
	FSummonRules Rules;
	if (Card.IsMonster() && !Card.bToken)
	{
		const FString& Text = Card.Data.Description;
		const bool bOnlySpecial = Text.Contains(TEXT("can only be Special Summoned"))
			|| Text.Contains(TEXT("must be Special Summoned"));
		Rules.bNoSpecialSummon = bOnlySpecial || Text.Contains(TEXT("This card cannot be Special Summoned."))
			|| Text.Contains(TEXT("cannot be Special Summoned except"));
		Rules.bNotFromGraveyard = Text.Contains(TEXT("cannot be Special Summoned from the Graveyard"));
		Rules.bNeedsToonWorld = Text.Contains(TEXT("ummoned unless \"Toon World\""));
		Rules.bNoNormalSummon = bOnlySpecial || Text.Contains(TEXT("cannot be Normal Summoned"));
	}
	return SummonRulesCache.Add(Card.Data.Id, Rules);
}

bool FDuelEngine::HasFaceUpCard(EDuelOwner Side, const TCHAR* Name) const
{
	auto Matches = [this, Name](const FDuelCard& Card) { return Card.IsValid() && Card.bFaceUp && IsName(Card, Name); };
	const FDuelSide& State = SideRef(Side);
	return State.Monsters.ContainsByPredicate(Matches) || State.Spells.ContainsByPredicate(Matches) || Matches(State.Field);
}

bool FDuelEngine::HasExodia(EDuelOwner Side) const
{
	static const TCHAR* Pieces[] = {
		TEXT("Exodia the Forbidden One"),
		TEXT("Right Leg of the Forbidden One"), TEXT("Left Leg of the Forbidden One"),
		TEXT("Right Arm of the Forbidden One"), TEXT("Left Arm of the Forbidden One")
	};
	for (const TCHAR* Piece : Pieces)
	{
		if (!SideRef(Side).Hand.ContainsByPredicate([this, Piece](const FDuelCard& Card) { return IsName(Card, Piece); }))
		{
			return false;
		}
	}
	return true;
}

FDuelVisualEvent& FDuelEngine::EmitVisual(EDuelVisualEventType Type, EDuelOwner Side, const FDuelCard* Card,
	int32 Amount, const FString& Text, bool bFaceDown, const FDuelVisualEventTargetInfo* TargetInfo)
{
	FDuelVisualEvent Event;
	Event.Type = Type;
	Event.Side = Side;
	Event.Amount = Amount;
	Event.Text = Text;
	Event.bFaceDown = bFaceDown;
	if (Card)
	{
		Event.CardUid = Card->Uid;
		Event.CardId = Card->Data.Id;
	}
	if (TargetInfo)
	{
		Event.TargetUid = TargetInfo->TargetUid;
		Event.TargetCardId = TargetInfo->TargetCardId;
		Event.Zone = TargetInfo->Zone;
		Event.TargetZone = TargetInfo->TargetZone;
		Event.bDirect = TargetInfo->bDirect;
	}
	VisualEvents.Add(Event);
	if (VisualEvents.Num() > 180)
	{
		VisualEvents.RemoveAt(0, VisualEvents.Num() - 180);
	}
	return VisualEvents.Last();
}

void FDuelEngine::ConsumeVisualEvents(TArray<FDuelVisualEvent>& OutEvents)
{
	OutEvents.Append(VisualEvents);
	VisualEvents.Reset();
}

void FDuelEngine::OnSpellActivated(const FDuelCard& Spell)
{
	for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (FDuelCard& Monster : SideRef(Owner).Monsters)
		{
			if (Monster.IsValid() && Monster.bFaceUp && IsName(Monster, TEXT("Legendary Flame Lord")))
			{
				++Monster.Counters;
				Log(FString::Printf(TEXT("Legendary Flame Lord gains a Spell Counter (%d)."), Monster.Counters), TEXT("effect"));
				EmitVisual(EDuelVisualEventType::Counter, Owner, &Monster, Monster.Counters, TEXT("SPELL COUNTER"));
			}
		}
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnCardActivated(Spell.Controller, false, &Spell);
	}
}

void FDuelEngine::Log(const FString& Message, const FString& Tone)
{
	FDuelLogEntry Entry;
	Entry.Turn = TurnNumber;
	Entry.Side = ActiveSide;
	Entry.Tone = Tone;
	Entry.Message = Message;
	LogEntries.Add(Entry);
	if (LogEntries.Num() > 160)
	{
		LogEntries.RemoveAt(0, LogEntries.Num() - 160);
	}
	if (bAiRunning)
	{
		LastAiMessage = Message;
	}
}

// ---------------------------------------------------------------------------
// Stats and continuous effects
// ---------------------------------------------------------------------------

bool FDuelEngine::HasField(EDuelOwner Side, const TCHAR* Name) const
{
	const FDuelSide& State = SideRef(Side);
	return State.Field.IsValid() && State.Field.bFaceUp && State.Field.Data.Name.Equals(Name, ESearchCase::IgnoreCase);
}

bool FDuelEngine::HasUmi(EDuelOwner Side) const
{
	bool bAnyField = false;
	for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		const FDuelSide& State = SideRef(Owner);
		if (State.Field.IsValid() && State.Field.bFaceUp)
		{
			bAnyField = true;
			if (State.Field.Data.Name == TEXT("Umi") || State.Field.Data.Name == TEXT("A Legendary Ocean"))
			{
				return true;
			}
		}
	}
	if (bAnyField)
	{
		return false;
	}
	// Maiden of the Aqua treats the field as Umi while no Field Spell is active.
	for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Card : SideRef(Owner).Monsters)
		{
			if (Card.IsValid() && Card.bFaceUp && IsName(Card, TEXT("Maiden of the Aqua")))
			{
				return true;
			}
		}
	}
	return false;
}

int32 FDuelEngine::EquipAtkBonus(const FDuelCard& Card) const
{
	int32 Bonus = 0;
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		const FDuelSide& State = SideRef(Side);
		for (const FDuelCard& Spell : State.Spells)
		{
			if (!Spell.IsValid() || !Spell.bFaceUp || Spell.EquippedToUid != Card.Uid)
			{
				continue;
			}
			if (EffectRuntime && EffectRuntime->HasEquipStatScript(Spell.Data.Id))
			{
				continue;
			}
			if (IsName(Spell, TEXT("Black Pendant"))) Bonus += 500;
			else if (IsName(Spell, TEXT("Burning Spear")) && Card.HasAttribute(TEXT("FIRE"))) Bonus += 400;
			else if (IsName(Spell, TEXT("Salamandra")) && Card.HasAttribute(TEXT("FIRE"))) Bonus += 700;
			else if (IsName(Spell, TEXT("Gust Fan")) && Card.HasAttribute(TEXT("WIND"))) Bonus += 400;
			else if (IsName(Spell, TEXT("Steel Shell")) && Card.HasAttribute(TEXT("WATER"))) Bonus += 400;
			else if (IsName(Spell, TEXT("Power of Kaishin")) && Card.Data.MonsterType == TEXT("Aqua")) Bonus += 300;
			else if (IsName(Spell, TEXT("Cyber Shield")) && (IsHarpieLady(Card) || IsName(Card, TEXT("Harpie Lady Sisters")))) Bonus += 500;
			else if (IsName(Spell, TEXT("United We Stand")))
			{
				int32 Count = 0;
				for (const FDuelCard& Own : SideRef(Spell.Controller).Monsters)
				{
					if (Own.IsValid() && Own.bFaceUp) ++Count;
				}
				Bonus += Count * 800;
			}
			else if (IsName(Spell, TEXT("Mage Power")))
			{
				Bonus += CountSpells(Spell.Controller) * 500;
			}
			else if (IsName(Spell, TEXT("Fusion Weapon")) && Card.IsFusion() && Card.Data.Level <= 6) Bonus += 1500;
		}
	}
	return Bonus;
}

int32 FDuelEngine::EquipDefBonus(const FDuelCard& Card) const
{
	int32 Bonus = 0;
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		const FDuelSide& State = SideRef(Side);
		for (const FDuelCard& Spell : State.Spells)
		{
			if (!Spell.IsValid() || !Spell.bFaceUp || Spell.EquippedToUid != Card.Uid)
			{
				continue;
			}
			if (EffectRuntime && EffectRuntime->HasEquipStatScript(Spell.Data.Id))
			{
				continue;
			}
			if (IsName(Spell, TEXT("Burning Spear")) && Card.HasAttribute(TEXT("FIRE"))) Bonus -= 200;
			else if (IsName(Spell, TEXT("Gust Fan")) && Card.HasAttribute(TEXT("WIND"))) Bonus -= 200;
			else if (IsName(Spell, TEXT("Steel Shell")) && Card.HasAttribute(TEXT("WATER"))) Bonus -= 200;
			else if (IsName(Spell, TEXT("Power of Kaishin")) && Card.Data.MonsterType == TEXT("Aqua")) Bonus += 300;
			else if (IsName(Spell, TEXT("United We Stand")))
			{
				int32 Count = 0;
				for (const FDuelCard& Own : SideRef(Spell.Controller).Monsters)
				{
					if (Own.IsValid() && Own.bFaceUp) ++Count;
				}
				Bonus += Count * 800;
			}
			else if (IsName(Spell, TEXT("Mage Power")))
			{
				Bonus += CountSpells(Spell.Controller) * 500;
			}
			else if (IsName(Spell, TEXT("Fusion Weapon")) && Card.IsFusion() && Card.Data.Level <= 6) Bonus += 1500;
		}
	}
	return Bonus;
}

void FDuelEngine::ApplyFieldStats(int32& Value, const FDuelCard& Card, bool bAtkStyle) const
{
	// The active Field Spell affects every monster on the field.  Shared by
	// GetAtk (bAtkStyle = true) and GetDef; Umi, A Legendary Ocean and Harpies'
	// Hunting Ground move DEF the same way as ATK, while Umiiruka and Rising
	// Air Current boost ATK by 500 and cut DEF by 400.
	const FDuelCard* Field = nullptr;
	if (Player.Field.IsValid() && Player.Field.bFaceUp) Field = &Player.Field;
	else if (Opponent.Field.IsValid() && Opponent.Field.bFaceUp) Field = &Opponent.Field;
	if (!Field)
	{
		return;
	}
	const FString& FieldName = Field->Data.Name;
	const FString& Type = Card.Data.MonsterType;
	const bool bLegacyFieldStats = !EffectRuntime || !EffectRuntime->HasFieldStatScript(Field->Data.Id);
	if (!bLegacyFieldStats)
	{
		return;
	}
	if (FieldName == TEXT("Umi"))
	{
		if (Type == TEXT("Fish") || Type == TEXT("Sea Serpent") || Type == TEXT("Thunder") || Type == TEXT("Aqua")) Value += 200;
		if (Type == TEXT("Machine") || Type == TEXT("Pyro")) Value -= 200;
	}
	else if (FieldName == TEXT("A Legendary Ocean") && Card.HasAttribute(TEXT("WATER")))
	{
		Value += 200;
	}
	else if (FieldName == TEXT("Umiiruka") && Card.HasAttribute(TEXT("WATER")))
	{
		Value += bAtkStyle ? 500 : -400;
	}
	else if (FieldName == TEXT("Rising Air Current") && Card.HasAttribute(TEXT("WIND")))
	{
		Value += bAtkStyle ? 500 : -400;
	}
	else if (FieldName == TEXT("Harpies' Hunting Ground") && Type == TEXT("Winged Beast"))
	{
		Value += 200;
	}
}

int32 FDuelEngine::GetAtk(const FDuelCard& Card) const
{
	if (!Card.IsMonster())
	{
		return 0;
	}

	int32 Value = Card.Data.Atk + Card.AtkBonus + EquipAtkBonus(Card);

	ApplyFieldStats(Value, Card, true);
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Source : SideRef(Side).Monsters)
		{
			if (!Source.IsValid() || !Source.bFaceUp) continue;
			if (IsName(Source, TEXT("Star Boy")))
			{
				if (Card.HasAttribute(TEXT("WATER"))) Value += 500;
				else if (Card.HasAttribute(TEXT("FIRE"))) Value -= 400;
			}
			else if (IsName(Source, TEXT("Bladefly")))
			{
				if (Card.HasAttribute(TEXT("WIND"))) Value += 500;
				else if (Card.HasAttribute(TEXT("EARTH"))) Value -= 400;
			}
			else if (IsName(Source, TEXT("Little Chimera")))
			{
				if (Card.HasAttribute(TEXT("FIRE"))) Value += 500;
				else if (Card.HasAttribute(TEXT("WATER"))) Value -= 400;
			}
			else if (IsName(Source, TEXT("Harpie's Pet Dragon")) && Source.Uid == Card.Uid)
			{
				int32 Harpies = 0;
				for (EDuelOwner HarpieSide : { EDuelOwner::Player, EDuelOwner::Opponent })
				{
					for (const FDuelCard& Harpie : SideRef(HarpieSide).Monsters)
					{
						if (Harpie.IsValid() && Harpie.bFaceUp && IsHarpieLady(Harpie)) ++Harpies;
					}
				}
				Value += Harpies * 300;
			}
			else if (IsName(Source, TEXT("Ultimate Baseball Kid")) && Source.Uid == Card.Uid)
			{
				int32 Fires = 0;
				for (EDuelOwner FireSide : { EDuelOwner::Player, EDuelOwner::Opponent })
				{
					for (const FDuelCard& OtherMonster : SideRef(FireSide).Monsters)
					{
						if (OtherMonster.IsValid() && OtherMonster.bFaceUp && OtherMonster.Uid != Source.Uid
							&& OtherMonster.HasAttribute(TEXT("FIRE")))
						{
							++Fires;
						}
					}
				}
				Value += Fires * 1000;
			}
		}
	}

	if (IsName(Card, TEXT("Spirit of Flames")) && Phase == EDuelPhase::Battle && Card.Controller == ActiveSide)
	{
		Value += 300;
	}
	if (IsName(Card, TEXT("Elemental Hero Shining Flare Wingman")))
	{
		for (const FDuelCard& GraveCard : SideRef(Card.Controller).Graveyard)
		{
			if (GraveCard.Data.Name.Contains(TEXT("Elemental Hero"))) Value += 300;
		}
	}
	if (EffectRuntime)
	{
		Value += EffectRuntime->GetAtkModifier(Card.Uid);
	}
	return FMath::Max(0, Value);
}

int32 FDuelEngine::GetDef(const FDuelCard& Card) const
{
	if (!Card.IsMonster())
	{
		return 0;
	}

	int32 Value = Card.Data.Def + EquipDefBonus(Card);

	ApplyFieldStats(Value, Card, false);

	if (IsName(Card, TEXT("Harpie's Pet Dragon")))
	{
		int32 Harpies = 0;
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Harpie : SideRef(Side).Monsters)
			{
				if (Harpie.IsValid() && Harpie.bFaceUp && IsHarpieLady(Harpie)) ++Harpies;
			}
		}
		Value += Harpies * 300;
	}
	if (EffectRuntime)
	{
		Value += EffectRuntime->GetDefModifier(Card.Uid);
	}
	return FMath::Max(0, Value);
}

int32 FDuelEngine::GetBattleAtk(const FDuelCard& Card, const FDuelCard* Target) const
{
	int32 Value = GetAtk(Card);
	if (Card.bFaceUp && IsElementalHero(Card) && Target && Target->bFaceUp)
	{
		const FDuelCard* Field = Player.Field.IsValid() ? &Player.Field : (Opponent.Field.IsValid() ? &Opponent.Field : nullptr);
		if (Field && Field->bFaceUp && Field->Data.Name == TEXT("Skyscraper"))
		{
			const int32 TargetAtk = GetAtk(*Target);
			if (Value < TargetAtk)
			{
				Value += 1000;
			}
		}
	}
	return Value;
}

int32 FDuelEngine::GetEffectiveLevel(const FDuelCard& Card) const
{
	int32 Level = Card.Data.Level;
	const FDuelCard* Field = Player.Field.IsValid() ? &Player.Field : (Opponent.Field.IsValid() ? &Opponent.Field : nullptr);
	if (Field && Field->bFaceUp && Field->Data.Name == TEXT("A Legendary Ocean") && Card.HasAttribute(TEXT("WATER")))
	{
		Level = FMath::Max(1, Level - 1);
	}
	if (const int32 Change = EffectRuntime ? EffectRuntime->GetLevelModifier(Card.Uid) : 0)
	{
		Level = FMath::Max(1, Level + Change);
	}
	return Level;
}

int32 FDuelEngine::GetHandLimit(EDuelOwner Side) const
{
	return HasFaceUpCard(EDuelOwner::Player, TEXT("Infinite Cards")) || HasFaceUpCard(EDuelOwner::Opponent, TEXT("Infinite Cards"))
		? 999 : HandLimit;
}

int32 FDuelEngine::ReplaceBattleDamage(int32 Amount, int32 SourceUid, EDuelOwner Receiver) const
{
	const FDuelCard* Source = FindMonster(SourceUid);
	if (Amount <= 0 || !Source || Source->Controller == Receiver) return Amount;
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Card : GetSide(Side).Spells)
		{
			if (Card.IsValid() && Card.bFaceUp && Card.EquippedToUid == SourceUid && IsName(Card, TEXT("Rod of the Mind's Eye"))) return 1000;
		}
	}
	return Amount;
}

int32 FDuelEngine::GetTributeCount(const FDuelCard& Card) const
{
	if (IsName(Card, TEXT("Swift Gaia the Fierce Knight")) && GetSide(Card.Controller).Hand.Num() == 1
		&& GetSide(Card.Controller).Hand[0].Uid == Card.Uid)
	{
		return 0;
	}
	const int32 Level = GetEffectiveLevel(Card);
	if (Level >= 7) return 2;
	if (Level >= 5) return 1;
	return 0;
}

bool FDuelEngine::IsNormalSummonLocked(const FDuelCard& Card) const
{
	const FSummonRules& Rules = GetSummonRules(Card);
	if (Card.IsFusion() || Card.IsRitual() || NormalSummonLockedNames().Contains(Card.Data.Name)
		|| Rules.bNoNormalSummon || (Rules.bNeedsToonWorld && !HasFaceUpCard(Card.Owner, TEXT("Toon World"))))
	{
		return true;
	}
	// Cave Dragon cannot be Normal Summoned while its controller already has a
	// monster on the field. The AI check uses the active side, so evaluate both
	// virtual hands safely: a card in hand is owned by the side being tested.
	if (IsName(Card, TEXT("Cave Dragon")) && CountMonsters(Card.Owner) > 0)
	{
		return true;
	}
	return false;
}

// ---------------------------------------------------------------------------
// Derived actions for the HUD
// ---------------------------------------------------------------------------

TArray<FDuelActionInfo> FDuelEngine::GetHandActions(int32 Uid)
{
	TArray<FDuelActionInfo> Actions;
	if (!CanPlayerAct())
	{
		return Actions;
	}
	if (Phase == EDuelPhase::Battle)
	{
		// Only a Quick-Play Spell can be played from the hand mid-battle.
		const FDuelCard* QuickCard = Player.Hand.FindByPredicate([Uid](const FDuelCard& C) { return C.Uid == Uid; });
		if (QuickCard && QuickCard->IsSpell() && QuickCard->Data.Subtype == TEXT("Quick-Play")
			&& CanAffordHandPlay(EDuelOwner::Player) && EmptySpellZone(EDuelOwner::Player) != INDEX_NONE
			&& !(EffectRuntime && EffectRuntime->IsCardActivationLocked(*QuickCard))
			&& IsActivationLegal(*QuickCard, EDuelTimingWindow::Battle, nullptr)
			&& HasActivationRequirements(*QuickCard))
		{
			FDuelActionInfo Activate;
			Activate.Action = EDuelAction::ActivateSpell;
			Activate.Label = TEXT("Activate Quick-Play");
			Actions.Add(Activate);
		}
		return Actions;
	}
	if (!IsMainPhase())
	{
		return Actions;
	}

	const FDuelCard* Card = nullptr;
	for (const FDuelCard& HandCard : Player.Hand)
	{
		if (HandCard.Uid == Uid)
		{
			Card = &HandCard;
			break;
		}
	}
	if (!Card || !CanAffordHandPlay(EDuelOwner::Player))
	{
		return Actions;
	}

	if (Card->IsMonster())
	{
		const bool bMaySummon = CanPlaceFromHand(EDuelOwner::Player, false);
		const bool bMaySet = CanPlaceFromHand(EDuelOwner::Player, true);
		if (!IsNormalSummonLocked(*Card) && (bMaySummon || bMaySet))
		{
			const int32 Required = GetTributeCount(*Card);
			const int32 Available = CountTributes(EDuelOwner::Player);
			const int32 Empty = EmptyMonsterZone(EDuelOwner::Player);
			const bool bCanPlace = Empty != INDEX_NONE || (Required > 0 && Available >= Required);
			if (bCanPlace && Available >= Required)
			{
				FDuelActionInfo Summon;
				Summon.Action = Required > 0 ? EDuelAction::TributeSummon : EDuelAction::NormalSummon;
				Summon.Label = Required > 0
					? FString::Printf(TEXT("Tribute Summon (%d)"), Required)
					: TEXT("Normal Summon");
				Summon.TributeCount = Required;
				if (bMaySummon) Actions.Add(Summon);

				FDuelActionInfo Set;
				Set.Action = EDuelAction::SetMonster;
				const TCHAR* SetLabel = MustSetFaceUp() ? TEXT("Summon in Defense") : TEXT("Set Monster");
				Set.Label = Required > 0
					? FString::Printf(TEXT("%s (%d tribute)"), SetLabel, Required)
					: FString(SetLabel);
				Set.TributeCount = Required;
				if (bMaySet) Actions.Add(Set);
			}
		}
		if (CanSpecialSummon(*Card) && EmptyMonsterZone(EDuelOwner::Player) != INDEX_NONE)
		{
			FDuelActionInfo Special;
			Special.Action = EDuelAction::SpecialSummon;
			Special.Label = SpecialSummonLabel(*Card);
			Actions.Add(Special);
		}
		else if (EffectRuntime && EffectRuntime->HasInherentSummon(*Card)
			&& EmptyMonsterZone(EDuelOwner::Player) != INDEX_NONE && EffectRuntime->CanInherentSummon(*Card))
		{
			FDuelActionInfo Special;
			Special.Action = EDuelAction::SpecialSummon;
			Special.Label = TEXT("Special Summon");
			Actions.Add(Special);
		}
	}
	else if (Card->IsSpell())
	{
		if (CanActivateSpellCard(*Card))
		{
			FDuelActionInfo Activate;
			Activate.Action = EDuelAction::ActivateSpell;
			Activate.Label = IsFieldSpellCard(*Card) ? TEXT("Activate Field Spell") : TEXT("Activate");
			Actions.Add(Activate);
		}
		if (!IsFieldSpellCard(*Card) && EmptySpellZone(EDuelOwner::Player) != INDEX_NONE)
		{
			FDuelActionInfo Set;
			Set.Action = EDuelAction::SetSpellTrap;
			Set.Label = Card->Data.Subtype == TEXT("Quick-Play") ? TEXT("Set Quick-Play") : TEXT("Set Spell");
			Actions.Add(Set);
		}
	}
	else if (Card->IsTrap())
	{
		if (EmptySpellZone(EDuelOwner::Player) != INDEX_NONE)
		{
			FDuelActionInfo Set;
			Set.Action = EDuelAction::SetSpellTrap;
			Set.Label = TEXT("Set Trap");
			Actions.Add(Set);
		}
	}
	if (EffectRuntime && Card->IsMonster() && !EffectRuntime->IsMonsterEffectLocked())
	{
		Actions.Append(EffectRuntime->GetManualActions(*Card));
	}
	return Actions;
}

TArray<FDuelActionInfo> FDuelEngine::GetMonsterActions(int32 Uid)
{
	TArray<FDuelActionInfo> Actions;
	if (!CanPlayerAct())
	{
		return Actions;
	}
	const FDuelCard* Card = FindMonster(Uid);
	if (!Card || Card->Controller != EDuelOwner::Player)
	{
		return Actions;
	}

	if (IsMainPhase())
	{
		if (!Card->bFaceUp)
		{
			if (CanFlipSummon(*Card))
			{
				FDuelActionInfo Flip;
				Flip.Action = EDuelAction::FlipSummon;
				Flip.Label = TEXT("Flip Summon");
				Actions.Add(Flip);
			}
		}
		else
		{
			if (CanChangePosition(*Card))
			{
				FDuelActionInfo Change;
				Change.Action = EDuelAction::ChangePosition;
				Change.Label = Card->Position == EDuelPosition::Attack ? TEXT("Change to Defense") : TEXT("Change to Attack");
				Actions.Add(Change);
			}
			Actions.Append(GetMonsterEffectActionsFor(*Card));
			if (CanContactFuseWith(*Card, EDuelOwner::Player))
			{
				Actions.Add({ EDuelAction::ContactFusion, TEXT("Banish and Fusion Summon"), 0 });
			}
		}
	}
	if (Phase == EDuelPhase::Battle && CanAttack(*Card))
	{
		FDuelActionInfo AttackAction;
		AttackAction.Action = EDuelAction::None;
		AttackAction.Label = TEXT("Attack");
		Actions.Add(AttackAction);
	}
	return Actions;
}

TArray<FDuelActionInfo> FDuelEngine::GetSpellTrapActions(int32 Uid)
{
	TArray<FDuelActionInfo> Actions;
	// Set Quick-Play Spells and Traps can be used in the Main Phases and the
	// Battle Phase of the player's own turn; on the opponent's turn they are
	// offered through response windows instead.
	if (!CanPlayerAct() || (!IsMainPhase() && Phase != EDuelPhase::Battle))
	{
		return Actions;
	}
	const FDuelCard* Card = FindSpellTrap(Uid);
	// Either duelist may fuse through a face-up Fusion Gate.
	if (Card && IsMainPhase() && CanUseFusionGate(*Card, EDuelOwner::Player))
	{
		Actions.Add({ EDuelAction::ActivateEffect, TEXT("Fusion Summon"), 0 });
		return Actions;
	}
	if (Card && EffectRuntime && IsMainPhase() && Card->bFaceUp && Card->Controller == EDuelOwner::Player)
	{
		return EffectRuntime->GetManualActions(*Card);
	}
	if (!Card || Card->Controller != EDuelOwner::Player || Card->bFaceUp || IsSetTooRecently(*Card))
	{
		return Actions;
	}
	const bool bSlowSpell = Card->IsSpell() && Card->Data.Subtype != TEXT("Quick-Play");
	if (bSlowSpell ? !CanActivateSpellCard(*Card) : !CanActivateSetCardInWindow(*Card, GetCurrentTimingWindow()))
	{
		return Actions;
	}
	FDuelActionInfo Action;
	if (Card->IsSpell())
	{
		Action.Action = EDuelAction::ActivateSpell;
		Action.Label = bSlowSpell ? TEXT("Activate Spell") : TEXT("Activate Quick-Play");
	}
	else
	{
		Action.Action = EDuelAction::ActivateTrap;
		Action.Label = TEXT("Activate Trap");
	}
	Actions.Add(Action);
	return Actions;
}

TArray<FDuelAttackTarget> FDuelEngine::GetAttackTargets(int32 AttackerUid) const
{
	TArray<FDuelAttackTarget> Targets;
	if (HasPendingChoice())
	{
		return Targets;
	}
	const FDuelCard* Attacker = FindMonster(AttackerUid);
	if (!Attacker || Attacker->Controller != EDuelOwner::Player || !CanAttack(*Attacker))
	{
		return Targets;
	}
	const bool bNoMonsters = CountMonsters(EDuelOwner::Opponent) == 0;
	const bool bDirectByEffect = !bNoMonsters
		&& ((IsName(*Attacker, TEXT("Amphibious Bugroth MK-3")) && HasUmi(EDuelOwner::Player))
			|| (EffectRuntime && EffectRuntime->CanAttackDirectly(*Attacker)));
	if (bNoMonsters)
	{
		Targets.Add({ 0, true, TEXT("Direct Attack") });
		return Targets;
	}
	if (bDirectByEffect)
	{
		// A card effect (or Umi + Bugroth) permits a direct attack even while
		// the opponent has monsters; expose both choices to the player.
		Targets.Add({ 0, true, TEXT("Direct Attack") });
	}
	for (int32 Zone = 0; Zone < Opponent.Monsters.Num(); ++Zone)
	{
		const FDuelCard& Monster = Opponent.Monsters[Zone];
		if (!Monster.IsValid() || !CanBeAttackTarget(*Attacker, Monster))
		{
			continue;
		}
		FDuelAttackTarget Target;
		Target.Uid = Monster.Uid;
		Target.bDirect = false;
		Target.Label = Monster.bFaceUp
			? FString::Printf(TEXT("Zone %d: %s (%d/%d)"), Zone + 1, *CardName(Monster), GetAtk(Monster), GetDef(Monster))
			: FString::Printf(TEXT("Zone %d: Set monster"), Zone + 1);
		Targets.Add(Target);
	}
	return Targets;
}

int32 FDuelEngine::GetRequiredTributes(int32 HandUid) const
{
	for (const FDuelCard& Card : Player.Hand)
	{
		if (Card.Uid == HandUid && Card.IsMonster() && !IsNormalSummonLocked(Card))
		{
			return GetTributeCount(Card);
		}
	}
	return 0;
}

bool FDuelEngine::CanPlaceFromHand(EDuelOwner Side, bool bSet) const
{
	if (SideRef(Side).bNormalSummoned) return false;
	if (!EffectRuntime) return true;
	if (bSet && EffectRuntime->IsMonsterSetLocked(Side)) return false;
	// Under Light of Intervention a Set is a Normal Summon as well.
	return (bSet && !MustSetFaceUp()) || !EffectRuntime->IsSummonLocked(Side, false);
}

bool FDuelEngine::CanNormalSummon(const FDuelCard& Card, TArray<int32>* OutTributeUids)
{
	if (!CanPlaceFromHand(EDuelOwner::Player, false))
	{
		return false;
	}
	if (!IsMainPhase() || !CanPlayerAct() || !Card.IsMonster() || IsNormalSummonLocked(Card))
	{
		return false;
	}
	if (!CanAffordHandPlay(EDuelOwner::Player))
	{
		return false;
	}
	const int32 Required = GetTributeCount(Card);
	const int32 Available = CountTributes(EDuelOwner::Player);
	const int32 Empty = EmptyMonsterZone(EDuelOwner::Player);
	if (Required == 0)
	{
		return Empty != INDEX_NONE;
	}
	if (Available < Required)
	{
		return false;
	}
	if (Empty == INDEX_NONE && Available == Required)
	{
		return false;
	}
	if (OutTributeUids)
	{
		OutTributeUids->Reset();
		TArray<FDuelCard*> Candidates = OwnMonsters(EDuelOwner::Player);
		Candidates.Sort([](const FDuelCard& A, const FDuelCard& B)
		{
			return A.Data.Atk < B.Data.Atk;
		});
		for (int32 I = 0; OutTributeUids->Num() < Required && I < Candidates.Num(); ++I)
		{
			if (!Candidates[I]->bNoTributeSummon) OutTributeUids->Add(Candidates[I]->Uid);
		}
	}
	return true;
}

// ---------------------------------------------------------------------------
// Summoning
// ---------------------------------------------------------------------------

bool FDuelEngine::CanSpecialSummon(const FDuelCard& Card)
{
	const EDuelOwner Side = Card.Controller;
	const FDuelSide& State = SideRef(Side);
	if (EffectRuntime && EffectRuntime->IsSummonLocked(Side, true))
	{
		return false;
	}
	if (!IsMainPhase() || bWinnerSet || ActiveSide != Side || (Side == EDuelOwner::Player && !CanPlayerAct()))
	{
		return false;
	}
	if (EmptyMonsterZone(Side) == INDEX_NONE || !CanAffordHandPlay(Side))
	{
		return false;
	}
	if (IsName(Card, TEXT("Elemental Hero Bubbleman")))
	{
		return State.Hand.Num() == 1;
	}
	if (IsName(Card, TEXT("Ocean Dragon Lord - Neo-Daedalus")))
	{
		return !IsTributeLocked() && FindMonsterByName(Side, TEXT("Levia-Dragon - Daedalus")) != nullptr;
	}
	if (EffectRuntime && EffectRuntime->IsGraveBanishLocked(Side))
	{
		// Every other Summon below removes monsters in the Graveyard from play.
		return false;
	}
	if (IsName(Card, TEXT("Spirit of Flames")) || IsName(Card, TEXT("Inferno")))
	{
		return State.Graveyard.ContainsByPredicate([](const FDuelCard& C) { return C.IsMonster() && C.HasAttribute(TEXT("FIRE")); });
	}
	if (IsName(Card, TEXT("Aqua Spirit")))
	{
		return State.Graveyard.ContainsByPredicate([](const FDuelCard& C) { return C.IsMonster() && C.HasAttribute(TEXT("WATER")); });
	}
	if (IsName(Card, TEXT("Fenrir")))
	{
		int32 Count = 0;
		for (const FDuelCard& C : State.Graveyard)
		{
			if (C.IsMonster() && C.HasAttribute(TEXT("WATER"))) ++Count;
		}
		return Count >= 2;
	}
	if (IsName(Card, TEXT("Garuda the Wind Spirit")) || IsName(Card, TEXT("Silpheed")))
	{
		return State.Graveyard.ContainsByPredicate([](const FDuelCard& C) { return C.IsMonster() && C.HasAttribute(TEXT("WIND")); });
	}
	return false;
}

FString FDuelEngine::SpecialSummonLabel(const FDuelCard& Card) const
{
	if (IsName(Card, TEXT("Fenrir"))) return TEXT("Special Summon (banish 2 WATER)");
	if (IsName(Card, TEXT("Ocean Dragon Lord - Neo-Daedalus"))) return TEXT("Special Summon (tribute Levia)");
	if (IsName(Card, TEXT("Elemental Hero Bubbleman"))) return TEXT("Special Summon");
	return TEXT("Special Summon (banish 1)");
}

bool FDuelEngine::SpecialSummonFor(EDuelOwner Side, int32 Uid, FString& OutError)
{
	const FDuelCard* HandCard = SideRef(Side).Hand.FindByPredicate([Uid](const FDuelCard& C) { return C.Uid == Uid; });
	if (!HandCard || !CanSpecialSummon(*HandCard))
	{
		if (EffectRuntime && EffectRuntime->IsSummonLocked(Side, true))
		{
			OutError = TEXT("Special Summons are currently locked.");
			return false;
		}
		if (HandCard && EffectRuntime && EffectRuntime->HasInherentSummon(*HandCard))
		{
			return EffectRuntime->ActivateInherentSummon(Uid, OutError);
		}
		OutError = TEXT("That monster cannot be Special Summoned right now.");
		return false;
	}

	// The Summon's cost: tribute one named monster, or banish monsters of an
	// Attribute from the Graveyard.
	const FDuelCard Source = *HandCard;
	const TCHAR* Attribute = nullptr;
	int32 BanishCount = 1;
	if (IsName(Source, TEXT("Spirit of Flames")) || IsName(Source, TEXT("Inferno"))) Attribute = TEXT("FIRE");
	else if (IsName(Source, TEXT("Aqua Spirit"))) Attribute = TEXT("WATER");
	else if (IsName(Source, TEXT("Garuda the Wind Spirit")) || IsName(Source, TEXT("Silpheed"))) Attribute = TEXT("WIND");
	else if (IsName(Source, TEXT("Fenrir")))
	{
		Attribute = TEXT("WATER");
		BanishCount = 2;
	}

	if (IsName(Source, TEXT("Ocean Dragon Lord - Neo-Daedalus")))
	{
		FDuelCard* Levia = FindMonsterByName(Side, TEXT("Levia-Dragon - Daedalus"));
		FDuelCard LeviaCopy;
		if (!Levia || !RemoveFromZone(LeviaCopy, Levia->Uid))
		{
			OutError = TEXT("Levia-Dragon - Daedalus is not on your field.");
			return false;
		}
		CleanupEquips(LeviaCopy);
		MoveToGrave(LeviaCopy, TEXT("tribute"), true);
		Log(TEXT("Levia-Dragon - Daedalus is tributed."), TEXT("summon"));
	}
	if (!Attribute)
	{
		CompleteSpecialSummon(Side, Uid);
		return true;
	}

	TArray<int32> Uids;
	TArray<const FDuelCard*> Cheapest;
	for (const FDuelCard& GraveCard : SideRef(Side).Graveyard)
	{
		if (GraveCard.IsMonster() && GraveCard.HasAttribute(Attribute))
		{
			Uids.Add(GraveCard.Uid);
			Cheapest.Add(&GraveCard);
		}
	}
	Cheapest.Sort([](const FDuelCard& A, const FDuelCard& B) { return A.Data.Atk < B.Data.Atk; });
	TArray<int32> Defaults;
	for (int32 I = 0; I < BanishCount && I < Cheapest.Num(); ++I)
	{
		Defaults.Add(Cheapest[I]->Uid);
	}
	ChooseCardsFor(Side, Source, FString::Printf(TEXT("Choose %d %s monster(s) in your Graveyard to banish for %s."),
		BanishCount, Attribute, *CardName(Source)), Uids, BanishCount, Defaults,
		[this, Side, Uid](const TArray<int32>& Picked)
		{
			for (int32 BanishUid : Picked)
			{
				FDuelCard Copy;
				if (RemoveFromZone(Copy, BanishUid))
				{
					MoveToBanished(Copy);
					Log(FString::Printf(TEXT("%s is banished."), *CardName(Copy)), TEXT("effect"));
				}
			}
			if (Picked.Num() > 0)
			{
				CompleteSpecialSummon(Side, Uid);
			}
		});
	return true;
}

void FDuelEngine::CompleteSpecialSummon(EDuelOwner Side, int32 Uid)
{
	FDuelCard Self;
	if (bWinnerSet || !RemoveFromZone(Self, Uid))
	{
		return;
	}
	if (!PlaceMonster(Side, Self, true, EDuelPosition::Attack))
	{
		MoveToGrave(Self, TEXT("no monster zone"), false);
		return;
	}
	if (Self.LastZone == EDuelZone::Hand) PayHandPlayCost(Side);
	ChooseSummonPosition(Side, Uid, [this, Side, Uid](FDuelCard& Summoned)
	{
		Log(FString::Printf(TEXT("%s Special %s %s."), *SideRef(Side).Name,
			Side == EDuelOwner::Player ? TEXT("Summon") : TEXT("Summons"), *CardName(Summoned)), TEXT("summon"));
		OnSummon(Summoned, true);
		FDuelCard* Live = bWinnerSet ? nullptr : FindMonster(Uid);
		if (Live) TriggerSummonTraps(*Live, false);
		CheckWinner();
	});
}

bool FDuelEngine::SpecialSummon(int32 Uid, FString& OutError)
{
	if (!CanPlayerAct() || !IsMainPhase())
	{
		OutError = TEXT("You cannot Special Summon right now.");
		return false;
	}
	return SpecialSummonFor(EDuelOwner::Player, Uid, OutError);
}

void FDuelEngine::OnSummon(FDuelCard& Card, bool bSpecial, int32 TributeCount, bool bFlipSummon)
{
	EDuelOwner Side = Card.Controller;
	FDuelSide& State = SideRef(Side);
	if (bSpecial && Side == EDuelOwner::Player)
	{
		++ResultStats.SpecialSummons;
	}
	Card.SummonedTurn = TurnNumber;
	Card.SetTurn = -1;
	SideRef(EffectSummoner < 0 ? Side : static_cast<EDuelOwner>(EffectSummoner)).LastSummonTurn = TurnNumber;
	FDuelVisualEvent& SummonEvent = EmitVisual(EDuelVisualEventType::Summon, Side, &Card, TributeCount, CardName(Card), false);
	SummonEvent.Zone = FindMonsterZone(Side, Card.Uid);

	if (IsName(Card, TEXT("Elemental Hero Bubbleman")))
	{
		int32 OwnFieldCards = 0;
		for (const FDuelCard& Own : State.Monsters) if (Own.IsValid()) ++OwnFieldCards;
		for (const FDuelCard& Own : State.Spells) if (Own.IsValid()) ++OwnFieldCards;
		if (State.Field.IsValid()) ++OwnFieldCards;
		if (State.Hand.Num() == 0 && OwnFieldCards == 1 && State.Deck.Num() >= 2)
		{
			Log(TEXT("Elemental Hero Bubbleman draws 2 cards."), TEXT("effect"));
			Draw(Side, 2);
		}
	}
	else if (IsName(Card, TEXT("Granadora")))
	{
		GainLp(Side, 1000, TEXT("Granadora"));
	}
	else if (IsName(Card, TEXT("Des Frog")) && TributeCount > 0 && !bFlipSummon)
	{
		int32 Tadpoles = 0;
		for (const FDuelCard& GraveCard : State.Graveyard)
		{
			if (IsName(GraveCard, TEXT("T.A.D.P.O.L.E."))) ++Tadpoles;
		}
		for (int32 I = 0; I < Tadpoles; ++I)
		{
			if (EmptyMonsterZone(Side) == INDEX_NONE) break;
			FDuelCard* Copy = FindMonsterInHand(Side, TEXT("Des Frog"));
			bool bFromDeck = false;
			if (!Copy)
			{
				Copy = FindCardInDeck(Side, TEXT("Des Frog"));
				bFromDeck = true;
			}
			if (!Copy) break;
			const int32 CopyUid = Copy->Uid;
			FDuelCard SummonCopy;
			RemoveFromZone(SummonCopy, CopyUid);
			if (PlaceMonster(Side, SummonCopy, true, EDuelPosition::Attack))
			{
				Log(FString::Printf(TEXT("%s Des Frog from the %s."), *SideDoes(Side, TEXT("Special Summon")),
					bFromDeck ? TEXT("Deck") : TEXT("hand")), TEXT("effect"));
				ChooseSummonPosition(Side, CopyUid, [this](FDuelCard& Placed) { OnSummon(Placed, true); });
			}
			else
			{
				// The card was removed from its zone, so never drop it if the
				// field filled up between the check and placement.
				MoveToGrave(SummonCopy, TEXT("no monster zone"), false);
			}
		}
	}
	else if ((IsName(Card, TEXT("Harpie Lady")) || IsName(Card, TEXT("Harpie Lady Sisters")) || IsName(Card, TEXT("Cyber Harpie Lady"))) && !bFlipSummon)
	{
		const EDuelOwner Opp = Other(Side);
		const EDuelOwner GroundSide = HasField(Side, TEXT("Harpies' Hunting Ground")) ? Side : Opp;
		if (HasField(GroundSide, TEXT("Harpies' Hunting Ground")))
		{
			// "Destroy 1 Spell or Trap Card on the field": the opponent's if there is one, but it has to be something.
			TArray<int32> Uids;
			for (EDuelOwner Owner : { Opp, Side })
			{
				for (const FDuelCard& Spell : SideRef(Owner).Spells) if (Spell.IsValid()) Uids.Add(Spell.Uid);
				if (SideRef(Owner).Field.IsValid()) Uids.Add(SideRef(Owner).Field.Uid);
			}
			const FDuelCard Ground = SideRef(GroundSide).Field;
			ChooseCardsFor(Side, Ground, TEXT("Choose a Spell or Trap Card to destroy with Harpies' Hunting Ground."), Uids, 1, { Uids[0] },
				[this](const TArray<int32>& Picked)
				{
					if (FDuelCard* Target = Picked.Num() > 0 ? FindSpellTrap(Picked[0]) : nullptr)
					{
						Log(FString::Printf(TEXT("Harpies' Hunting Ground destroys %s."), *CardName(*Target)), TEXT("effect"));
						DestroySpellTrap(*Target, true);
					}
				});
		}
	}

	if (bWinnerSet)
	{
		return;
	}
	if (IsName(Card, TEXT("Harpies' Hunting Ground")))
	{
		// The field card itself never has a summon effect.
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnSummon(Card, bSpecial, bFlipSummon, TributeCount);
	}
}

bool FDuelEngine::NormalSummon(int32 Uid, const TArray<int32>& TributeUids, bool bSet, FString& OutError)
{
	if (!CanPlayerAct() || !IsMainPhase())
	{
		OutError = TEXT("You cannot Summon right now.");
		return false;
	}
	if (Player.bNormalSummoned)
	{
		OutError = TEXT("You have already Normal Summoned this turn.");
		return false;
	}
	FDuelCard* HandCard = nullptr;
	for (FDuelCard& Card : Player.Hand)
	{
		if (Card.Uid == Uid)
		{
			HandCard = &Card;
			break;
		}
	}
	if (!HandCard || !HandCard->IsMonster() || IsNormalSummonLocked(*HandCard))
	{
		OutError = TEXT("That card cannot be Normal Summoned.");
		return false;
	}
	if (!CanPlaceFromHand(EDuelOwner::Player, bSet))
	{
		OutError = bSet ? TEXT("Monsters cannot be Set right now.") : TEXT("Normal Summons are currently locked.");
		return false;
	}

	const int32 Required = GetTributeCount(*HandCard);
	if (Required > 0 && IsTributeLocked())
	{
		OutError = TEXT("No monster can be Tributed right now.");
		return false;
	}
	if (!CanAffordHandPlay(EDuelOwner::Player))
	{
		OutError = TEXT("You cannot pay the Life Points this card demands.");
		return false;
	}
	if (bSet && Required == 0 && IsName(*HandCard, TEXT("Swift Gaia the Fierce Knight")))
	{
		OutError = TEXT("Without Tributes this monster can only be Summoned face-up.");
		return false;
	}
	if (TributeUids.Num() != Required)
	{
		OutError = FString::Printf(TEXT("This Summon requires %d tribute(s)."), Required);
		return false;
	}
	if (EmptyMonsterZone(EDuelOwner::Player) == INDEX_NONE && Required == 0)
	{
		OutError = TEXT("All of your Monster Zones are occupied.");
		return false;
	}

	TSet<int32> SeenTributes;
	TArray<FDuelCard> Tributes;
	for (int32 TributeUid : TributeUids)
	{
		if (SeenTributes.Contains(TributeUid))
		{
			OutError = TEXT("A monster cannot be tributed twice.");
			return false;
		}
		const FDuelCard* Offered = FindMonster(TributeUid);
		if (Offered && Offered->bNoTributeSummon)
		{
			OutError = TEXT("That Token cannot be Tributed for a Tribute Summon.");
			return false;
		}
		SeenTributes.Add(TributeUid);
		FDuelCard* FieldMonster = FindMonster(TributeUid);
		if (!FieldMonster || FieldMonster->Controller != EDuelOwner::Player)
		{
			OutError = TEXT("One of the selected tributes is not on your field.");
			return false;
		}
		Tributes.Add(*FieldMonster);
	}

	const FString SummonName = HandCard->Data.Name;
	// A Tribute Summon frees a zone, so it is legal even with a full field.
	FDuelCard SelfCard;
	if (!RemoveFromZone(SelfCard, Uid))
	{
		OutError = TEXT("The card is no longer in your hand.");
		return false;
	}

	for (const FDuelCard& Tribute : Tributes)
	{
		FDuelCard TributeCopy;
		if (RemoveFromZone(TributeCopy, Tribute.Uid))
		{
			CleanupEquips(TributeCopy);
			MoveToGrave(TributeCopy, TEXT("tribute summon"), true);
			if (bWinnerSet)
			{
				// A Graveyard trigger ended the duel during the summon.  Put
				// the would-be summoned card back so it is not lost between
				// zones; the result is already final.
				SideRef(EDuelOwner::Player).Hand.Add(SelfCard);
				return true;
			}
		}
	}
	if (Required > 0)
	{
		Log(FString::Printf(TEXT("You Tribute Summon %s with %d tribute(s)."), *SummonName, Required), TEXT("summon"));
	}
	else
	{
		Log(FString::Printf(TEXT("You %s %s."), bSet ? TEXT("Set") : TEXT("Normal Summon"), *SummonName), TEXT("summon"));
	}
	const bool bFaceDown = bSet && !MustSetFaceUp();
	if (!PlaceMonster(EDuelOwner::Player, SelfCard, !bFaceDown, bSet ? EDuelPosition::Defense : EDuelPosition::Attack))
	{
		MoveToGrave(SelfCard, TEXT("no monster zone"), false);
		OutError = TEXT("There was no room for the monster.");
		return false;
	}
	Player.bNormalSummoned = true;
	PayHandPlayCost(EDuelOwner::Player);

	FDuelCard* Placed = bWinnerSet ? nullptr : FindMonster(Uid);
	if (Placed)
	{
		if (bFaceDown)
		{
			FDuelVisualEvent& SetEvent = EmitVisual(EDuelVisualEventType::SetCard, EDuelOwner::Player, Placed, Required, SummonName, true);
			SetEvent.Zone = FindMonsterZone(EDuelOwner::Player, Uid);
		}
		else
		{
			OnSummon(*Placed, false, Required);
		}
		if (!bWinnerSet && FindMonster(Uid))
		{
			if (bFaceDown) AfterMonsterSet(Uid, Required);
			else TriggerSummonTraps(*FindMonster(Uid), true);
		}
	}
	CheckWinner();
	return true;
}

void FDuelEngine::AfterMonsterSet(int32 Uid, int32 TributeCount)
{
	// Setting a monster is not a Summon: only cards that name it may answer.
	FDuelCard* Card = FindMonster(Uid);
	if (!Card || !EffectRuntime) return;
	EffectRuntime->OnMonsterSet(*Card, TributeCount);
	if (!bWinnerSet && EffectRuntime->GetDeferredResponseCount() > 0) OfferDeferredScriptResponses();
}

bool FDuelEngine::CanAffordHandPlay(EDuelOwner Side) const
{
	const int32 Cost = EffectRuntime ? EffectRuntime->GetHandPlayCost() : 0;
	return Cost == 0 || SideRef(Side).LP > Cost;
}

void FDuelEngine::PayHandPlayCost(EDuelOwner Side)
{
	const int32 Cost = EffectRuntime ? EffectRuntime->GetHandPlayCost() : 0;
	if (Cost > 0) PayLp(Side, Cost, TEXT("Chain Energy"));
}

bool FDuelEngine::CanFlipSummon(const FDuelCard& Card) const
{
	return Card.IsValid() && !Card.bFaceUp && Card.SetTurn < TurnNumber
		&& !(EffectRuntime && (EffectRuntime->IsPositionChangeLocked(Card) || EffectRuntime->IsFlipSummonLocked(Card.Controller)));
}

bool FDuelEngine::FlipSummon(int32 Uid, FString& OutError)
{
	if (!CanPlayerAct() || !IsMainPhase())
	{
		OutError = TEXT("You cannot Flip Summon right now.");
		return false;
	}
	return FlipSummonFor(EDuelOwner::Player, Uid, OutError);
}

bool FDuelEngine::FlipSummonFor(EDuelOwner Side, int32 Uid, FString& OutError)
{
	FDuelCard* Card = FindMonster(Uid);
	if (!Card || Card->Controller != Side || !CanFlipSummon(*Card))
	{
		OutError = TEXT("That monster cannot be Flip Summoned.");
		return false;
	}
	Card->bFaceUp = true;
	Card->Position = EDuelPosition::Attack;
	Card->PositionChangedTurn = TurnNumber;
	Log(FString::Printf(TEXT("%s Flip %s %s."), *SideRef(Side).Name,
		Side == EDuelOwner::Player ? TEXT("Summon") : TEXT("Summons"), *CardName(*Card)), TEXT("summon"));
	OnSummon(*Card, false, 0, true);
	if (!bWinnerSet)
	{
		if (FDuelCard* FlipCard = FindMonster(Uid))
		{
			TriggerFlipEffect(*FlipCard, Side);
		}
	}
	if (!bWinnerSet && FindMonster(Uid))
	{
		// Trap Hole checks "Normal or Flip Summon"; the boolean here means
		// "not a Special Summon" inside TriggerSummonTraps.
		TriggerSummonTraps(*FindMonster(Uid), true);
	}
	CheckWinner();
	return true;
}

bool FDuelEngine::CanChangePosition(const FDuelCard& Card) const
{
	// Once per turn, never on the turn it was Summoned, and not after it has
	// attacked this turn.
	return Card.IsValid() && Card.bFaceUp && Card.PositionChangedTurn != TurnNumber
		&& Card.SummonedTurn != TurnNumber && Card.AttacksUsed == 0
		&& !(EffectRuntime && EffectRuntime->IsPositionChangeLocked(Card));
}

bool FDuelEngine::ChangePosition(int32 Uid, FString& OutError)
{
	if (!CanPlayerAct() || !IsMainPhase())
	{
		OutError = TEXT("You cannot change battle positions right now.");
		return false;
	}
	return ChangePositionFor(EDuelOwner::Player, Uid, OutError);
}

bool FDuelEngine::ChangePositionFor(EDuelOwner Side, int32 Uid, FString& OutError)
{
	FDuelCard* Card = FindMonster(Uid);
	if (!Card || Card->Controller != Side || !CanChangePosition(*Card))
	{
		OutError = Card && Card->AttacksUsed > 0
			? TEXT("A monster that attacked cannot change position this turn.")
			: TEXT("That monster cannot change position this turn.");
		return false;
	}
	const EDuelPosition PreviousPosition = Card->Position;
	Card->Position = Card->Position == EDuelPosition::Attack ? EDuelPosition::Defense : EDuelPosition::Attack;
	Card->PositionChangedTurn = TurnNumber;
	Log(FString::Printf(TEXT("%s is now in %s Position."), *CardName(*Card),
		Card->Position == EDuelPosition::Attack ? TEXT("Attack") : TEXT("Defense")), TEXT("effect"));
	EmitVisual(EDuelVisualEventType::Position, Side, Card, 0,
		Card->Position == EDuelPosition::Attack ? TEXT("ATTACK") : TEXT("DEFENSE"));
	if (EffectRuntime)
	{
		EffectRuntime->OnPositionChanged(*Card, PreviousPosition);
		EffectRuntime->RecomputeContinuous();
	}
	return true;
}

void FDuelEngine::EnterBattlePhase()
{
	if (!CanPlayerAct() || Phase != EDuelPhase::Main1 || !IsBattlePhaseAllowed())
	{
		return;
	}
	Phase = EDuelPhase::Battle;
	bBattlePhaseThisTurn = true;
	Log(TEXT("You enter the Battle Phase."), TEXT("phase"));
	EmitVisual(EDuelVisualEventType::PhaseChange, EDuelOwner::Player, nullptr, 0, TEXT("BATTLE PHASE"));
	if (EffectRuntime)
	{
		EffectRuntime->OnBattleStart(EDuelOwner::Player);
	}
	if (!HasPendingChoice())
	{
		AiRespondWithSetCard(EDuelTimingWindow::Battle);
	}
}

void FDuelEngine::EndBattlePhase()
{
	if (!CanPlayerAct() || Phase != EDuelPhase::Battle)
	{
		return;
	}
	Phase = EDuelPhase::Main2;
	Log(TEXT("You end the Battle Phase."), TEXT("phase"));
	EmitVisual(EDuelVisualEventType::PhaseChange, EDuelOwner::Player, nullptr, 0, TEXT("MAIN PHASE 2"));
	if (EffectRuntime)
	{
		EffectRuntime->OnBattleEnd();
	}
}

void FDuelEngine::EndBattlePhaseByEffect()
{
	if (bWinnerSet || Phase != EDuelPhase::Battle)
	{
		return;
	}
	Phase = EDuelPhase::Main2;
	Log(TEXT("The Battle Phase ends."), TEXT("phase"));
	EmitVisual(EDuelVisualEventType::PhaseChange, ActiveSide, nullptr, 0, TEXT("BATTLE PHASE ENDS"));
	if (EffectRuntime && !bAiRunning)
	{
		// The opponent's turn loop closes its own Battle Phase.
		EffectRuntime->OnBattleEnd();
	}
}

void FDuelEngine::SummonTokens(EDuelOwner Side, const FDuelTokenSpec& Spec, int32 Count)
{
	for (int32 I = 0; I < Count && !bWinnerSet; ++I)
	{
		FDuelCard Token;
		Token.Uid = ++UidCounter;
		Token.Owner = Side;
		Token.bToken = true;
		Token.bNoTributeSummon = Spec.bNoTributeSummon;
		Token.bCannotAttack = Spec.bCannotAttack;
		Token.TokenDamage = Spec.DestroyDamage;
		Token.TokenBattleDamage = Spec.BattleDamage;
		Token.Data.Name = Spec.Name;
		Token.Data.CardType = TEXT("Normal Monster");
		Token.Data.Subtype = TEXT("Token");
		Token.Data.MonsterType = Spec.MonsterType;
		Token.Data.Attribute = Spec.Attribute;
		Token.Data.Level = Spec.Level;
		Token.Data.Atk = Spec.Atk;
		Token.Data.Def = Spec.Def;
		if (!PlaceMonster(Side, Token, true, Spec.Position))
		{
			return;
		}
		if (FDuelCard* Placed = FindMonster(Token.Uid))
		{
			Placed->bSpecialSummoned = true;
			Log(FString::Printf(TEXT("%s is Special Summoned to %s's side."), *Spec.Name, *SideRef(Side).Name), TEXT("summon"));
			OnSummon(*Placed, true);
		}
	}
}

// ---------------------------------------------------------------------------
// Battle
// ---------------------------------------------------------------------------

bool FDuelEngine::CanAttack(const FDuelCard& Card) const
{
	if (bWinnerSet || Phase != EDuelPhase::Battle || Card.Controller != ActiveSide)
	{
		return false;
	}
	if (!Card.IsValid() || !Card.IsMonster() || !Card.bFaceUp || Card.bHasAttacked)
	{
		return false;
	}
	if (Card.Position != EDuelPosition::Attack && !(EffectRuntime && EffectRuntime->CanAttackInDefense(Card.Uid)))
	{
		return false;
	}
	if (Card.bCannotAttack || (EffectRuntime && !EffectRuntime->CanCardAttack(Card)))
	{
		return false;
	}
	if (IsTributeLocked() && EffectRuntime->GetAttackTributeCost(Card.Uid) > 0)
	{
		return false;
	}
	if (IsName(Card, TEXT("Cave Dragon")))
	{
		bool bOtherDragon = false;
		for (const FDuelCard& Monster : SideRef(Card.Controller).Monsters)
		{
			if (Monster.IsValid() && Monster.Uid != Card.Uid && Monster.bFaceUp && IsDragon(Monster))
			{
				bOtherDragon = true;
				break;
			}
		}
		if (!bOtherDragon)
		{
			return false;
		}
	}
	// Gora Turtle prevents monsters with 1900 or more ATK from attacking.
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& OpponentMonster : SideRef(Side).Monsters)
		{
			if (OpponentMonster.IsValid() && OpponentMonster.bFaceUp && IsName(OpponentMonster, TEXT("Gora Turtle"))
				&& GetAtk(Card) >= 1900)
			{
				return false;
			}
		}
	}
	return true;
}

bool FDuelEngine::IsSpellTrapReason(const FString& Reason) const
{
	if (Reason.IsEmpty() || Reason == TEXT("its own effect") || Reason == TEXT("end of the turn")) return false;
	// The monster that did it is still somewhere in the duel; a Spell may be between zones.
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		const FDuelSide& State = GetSide(Side);
		for (const TArray<FDuelCard>* Zone : { &State.Monsters, &State.Graveyard, &State.Hand, &State.Deck, &State.Banished, &State.Extra, &State.Spells })
		{
			for (const FDuelCard& Card : *Zone)
			{
				if (Card.IsValid() && Card.Data.Name == Reason) return Card.IsSpell() || Card.IsTrap();
			}
		}
	}
	return true;
}

bool FDuelEngine::CanBeAttackTarget(const FDuelCard& Attacker, const FDuelCard& Target) const
{
	return !EffectRuntime || (EffectRuntime->CanBeAttacked(Target) && EffectRuntime->CanTarget(Attacker, Target));
}

bool FDuelEngine::Attack(int32 AttackerUid, int32 TargetUid, FString& OutError)
{
	if (!IsPlayerTurn())
	{
		OutError = TEXT("It is not your turn.");
		return false;
	}
	return ExecuteAttack(EDuelOwner::Player, AttackerUid, TargetUid, OutError);
}

bool FDuelEngine::ExecuteAttack(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid, FString& OutError)
{
	if (HasPendingChoice())
	{
		OutError = TEXT("Answer the pending choice first.");
		return false;
	}
	if (bWinnerSet || Phase != EDuelPhase::Battle || ActiveSide != AttackerSide)
	{
		OutError = TEXT("You cannot attack right now.");
		return false;
	}
	FDuelCard* Attacker = FindMonster(AttackerUid);
	if (!Attacker || Attacker->Controller != AttackerSide || !CanAttack(*Attacker))
	{
		OutError = TEXT("That monster cannot attack.");
		return false;
	}
	EDuelOwner DefenderSide = Other(AttackerSide);
	FDuelCard* Target = TargetUid > 0 ? FindMonster(TargetUid) : nullptr;
	if (Target && (Target->Controller != DefenderSide || !CanBeAttackTarget(*Attacker, *Target)))
	{
		OutError = TEXT("That is not a valid attack target.");
		return false;
	}
	const bool bDirectAllowed = CountMonsters(DefenderSide) == 0
		|| (IsName(*Attacker, TEXT("Amphibious Bugroth MK-3")) && HasUmi(AttackerSide))
		|| (EffectRuntime && EffectRuntime->CanAttackDirectly(*Attacker));
	if (!Target && !bDirectAllowed)
	{
		OutError = TEXT("You must choose an attack target.");
		return false;
	}
	if (EffectRuntime && !EffectRuntime->CanDeclareAttack(*Attacker, Target == nullptr))
	{
		OutError = TEXT("That monster cannot declare this attack.");
		return false;
	}

	if (EffectRuntime)
	{
		if (const int32 Lp = EffectRuntime->GetAttackLpCost(AttackerUid))
		{
			PayLp(AttackerSide, Lp, CardName(*Attacker));
			if (bWinnerSet)
			{
				return true;
			}
		}
		if (const int32 Tributes = EffectRuntime->GetAttackTributeCost(AttackerUid))
		{
			TArray<FDuelCard> Others = SideRef(AttackerSide).Monsters.FilterByPredicate([AttackerUid](const FDuelCard& Monster)
			{
				return Monster.IsValid() && Monster.Uid != AttackerUid;
			});
			Others.Sort([this, AttackerSide](const FDuelCard& A, const FDuelCard& B)
			{
				return AiFieldValue(A, AttackerSide) < AiFieldValue(B, AttackerSide);
			});
			TArray<int32> Uids;
			for (const FDuelCard& Monster : Others) Uids.Add(Monster.Uid);
			const FDuelCard Source = *Attacker;
			ChooseCardsFor(AttackerSide, Source, FString::Printf(TEXT("Tribute a monster so %s can attack."), *CardName(Source)),
				Uids, Tributes, Uids, [this, AttackerSide, AttackerUid, TargetUid](const TArray<int32>& Picked)
				{
					for (int32 Uid : Picked)
					{
						FDuelCard Tribute;
						if (!bWinnerSet && FindMonster(Uid) && RemoveFromZone(Tribute, Uid))
						{
							CleanupEquips(Tribute);
							Log(FString::Printf(TEXT("%s is Tributed for the attack."), *CardName(Tribute)), TEXT("effect"));
							MoveToGrave(Tribute, TEXT("tribute"), true);
						}
					}
					if (!bWinnerSet && Phase == EDuelPhase::Battle)
					{
						DeclareAttack(AttackerSide, AttackerUid, TargetUid);
					}
				});
			return true;
		}
	}
	DeclareAttack(AttackerSide, AttackerUid, TargetUid);
	return true;
}

void FDuelEngine::DeclareAttack(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid)
{
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		SideRef(Side).bAttackDamageZero = false;
		SideRef(Side).DirectDamageDealt = 0;
		SideRef(Side).BattleDamageTaken = 0;
	}
	const EDuelOwner DefenderSide = Other(AttackerSide);
	FDuelCard* Attacker = FindMonster(AttackerUid);
	FDuelCard* Target = TargetUid > 0 ? FindMonster(TargetUid) : nullptr;
	if (!Attacker || Attacker->Controller != AttackerSide || (TargetUid > 0 && !Target))
	{
		return;
	}
	const bool bDirectAllowed = CountMonsters(DefenderSide) == 0
		|| (IsName(*Attacker, TEXT("Amphibious Bugroth MK-3")) && HasUmi(AttackerSide))
		|| (EffectRuntime && EffectRuntime->CanAttackDirectly(*Attacker));

	Attacker->bHasAttacked = true;
	++Attacker->AttacksUsed;
	const FString AttackerName = CardName(*Attacker);
	{
		// D6: emitted through EmitVisual so the attack event lives on the
		// same 180-entry retention path as every other event.
		FDuelVisualEventTargetInfo AttackInfo;
		AttackInfo.Zone = FindMonsterZone(AttackerSide, Attacker->Uid);
		AttackInfo.TargetUid = Target ? Target->Uid : 0;
		AttackInfo.TargetCardId = Target && !IsSecretCard(*Target) ? Target->Data.Id : 0;
		AttackInfo.TargetZone = Target ? FindMonsterZone(DefenderSide, Target->Uid) : INDEX_NONE;
		AttackInfo.bDirect = Target == nullptr;
		EmitVisual(EDuelVisualEventType::Attack, AttackerSide, Attacker, 0,
			Target ? PublicCardName(*Target) : TEXT("Direct Attack"), false, &AttackInfo);
	}
	const FDuelCard* DeclaredAttacker = FindMonster(AttackerUid);
	Log(FString::Printf(TEXT("%s attacks%s!"),
		DeclaredAttacker ? *CardName(*DeclaredAttacker) : *SideRef(AttackerSide).Name,
		Target ? *FString::Printf(TEXT(" %s"), *PublicCardName(*Target)) : TEXT(" directly")), TEXT("battle"));

	// An attack that stops before the response window takes the Trap
	// responses it raised (Sakuretsu Armor, ...) with it.
	auto AbortAttack = [this]()
	{
		if (EffectRuntime)
		{
			EffectRuntime->ClearDeferredResponses();
		}
	};
	if (EffectRuntime)
	{
		EffectRuntime->OnAttackDeclared(*Attacker, Target);
		if (bWinnerSet || !FindMonster(AttackerUid))
		{
			AbortAttack();
			return;
		}
		Attacker = FindMonster(AttackerUid);
		if (TargetUid > 0)
		{
			Target = FindMonster(TargetUid);
			if (!Target)
			{
				AbortAttack();
			return;
			}
		}
		EffectRuntime->OnAttackTarget(*Attacker, Target);
		if (EffectRuntime->ConsumeAttackNegated())
		{
			Log(FString::Printf(TEXT("%s's attack is negated."), *AttackerName), TEXT("effect"));
			AbortAttack();
			return;
		}
		if (bWinnerSet || !FindMonster(AttackerUid))
		{
			AbortAttack();
			return;
		}
		Attacker = FindMonster(AttackerUid);
		if (TargetUid > 0)
		{
			Target = FindMonster(TargetUid);
			if (!Target)
			{
				AbortAttack();
			return;
			}
		}
	}

	if (DefenderSide == EDuelOwner::Player && UsesPlayerResponseWindows()
		&& OpenAttackResponseWindow(AttackerSide, AttackerUid, TargetUid, bDirectAllowed))
	{
		// The rest of the attack runs once the player has answered.
		return;
	}
	ContinueAttackAfterResponses(AttackerSide, AttackerUid, TargetUid, bDirectAllowed);
}

void FDuelEngine::ResolveKuribohLv10(EDuelOwner DefenderSide, EDuelOwner AttackerSide)
{
	FDuelCard* Kuriboh = FindMonsterByName(DefenderSide, TEXT("Winged Kuriboh LV10"));
	if (!Kuriboh || !Kuriboh->bFaceUp)
	{
		return;
	}
	const int32 KuribohUid = Kuriboh->Uid;
	Log(TEXT("Winged Kuriboh LV10 activates!"), TEXT("effect"));
	EmitVisual(EDuelVisualEventType::Effect, DefenderSide, Kuriboh, 0, TEXT("WINGED KURIBOH LV10"));
	TArray<int32> Attackers;
	int32 Burn = 0;
	for (const FDuelCard& Monster : SideRef(AttackerSide).Monsters)
	{
		if (Monster.IsValid() && Monster.bFaceUp && Monster.Position == EDuelPosition::Attack)
		{
			Attackers.Add(Monster.Uid);
			Burn += GetAtk(Monster);
		}
	}
	FDuelCard Sacrifice;
	if (RemoveFromZone(Sacrifice, KuribohUid))
	{
		CleanupEquips(Sacrifice);
		MoveToGrave(Sacrifice, TEXT("tribute"), true);
	}
	BeginDestroyGroup();
	for (int32 Uid : Attackers)
	{
		if (bWinnerSet)
		{
			break;
		}
		if (FDuelCard* Monster = FindMonster(Uid))
		{
			DestroyMonster(*Monster, false, nullptr, false, TEXT("Winged Kuriboh LV10"));
		}
	}
	EndDestroyGroup();
	if (!bWinnerSet)
	{
		InflictDamage(AttackerSide, Burn, TEXT("Winged Kuriboh LV10"));
	}
	CheckWinner();
}

void FDuelEngine::ResetMultiAttackAfterNegation(int32 AttackerUid)
{
	// The attack was negated or the Battle Phase ended. Multi-attack monsters
	// still get their second swing if they survived a negated attack (for
	// example, Magic Cylinder).
	if (FDuelCard* Still = FindMonster(AttackerUid))
	{
		const bool bMermaidExtra = IsName(*Still, TEXT("Mermaid Knight"))
			&& HasUmi(Still->Controller) && Still->AttacksUsed < 2;
		const bool bGrayWingExtra = Still->ExtraAttacks > 0 && Still->AttacksUsed <= 1;
		if (bMermaidExtra || bGrayWingExtra)
		{
			Still->bHasAttacked = false;
		}
	}
}

bool FDuelEngine::CanStillAttackDirectly(const FDuelCard& Attacker) const
{
	return CountMonsters(Other(Attacker.Controller)) == 0
		|| (IsName(Attacker, TEXT("Amphibious Bugroth MK-3")) && HasUmi(Attacker.Controller))
		|| (EffectRuntime && EffectRuntime->CanAttackDirectly(Attacker));
}

void FDuelEngine::ReplayAttack(FDuelCard& Attacker)
{
	// The monster count changed, so the attacker may choose again (or not attack at all).
	Attacker.bHasAttacked = false;
	Attacker.AttacksUsed = FMath::Max(0, Attacker.AttacksUsed - 1);
	Log(FString::Printf(TEXT("The battle changed; %s's attack is replayed."), *CardName(Attacker)), TEXT("battle"));
}

void FDuelEngine::ContinueAttackAfterResponses(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid,
	bool bDirectAllowed)
{
	if (bWinnerSet || Phase != EDuelPhase::Battle || ActiveSide != AttackerSide)
	{
		return;
	}
	FDuelCard* Attacker = FindMonster(AttackerUid);
	if (!Attacker || Attacker->Controller != AttackerSide)
	{
		return;
	}
	const EDuelOwner DefenderSide = Other(AttackerSide);
	// The player answers their own defensive cards in the response window;
	// only an AI defender (or the legacy flow) uses the automatic picks below.
	const bool bPlayerDefendsManually = DefenderSide == EDuelOwner::Player && UsesPlayerResponseWindows();
	if (bPlayerDefendsManually)
	{
		// The player's response may have changed the battle.
		if (!Attacker->bFaceUp || (Attacker->Position != EDuelPosition::Attack
			&& !(EffectRuntime && EffectRuntime->CanAttackInDefense(AttackerUid))))
		{
			Log(FString::Printf(TEXT("%s can no longer attack."), *CardName(*Attacker)), TEXT("battle"));
			return;
		}
		const FDuelCard* CurrentTarget = TargetUid > 0 ? FindMonster(TargetUid) : nullptr;
		const bool bTargetGone = TargetUid > 0 && (!CurrentTarget || CurrentTarget->Controller != DefenderSide);
		if (bTargetGone || (TargetUid == 0 && !CanStillAttackDirectly(*Attacker)))
		{
			ReplayAttack(*Attacker);
			return;
		}
	}
	FDuelCard* Target = nullptr;
	if (TargetUid > 0)
	{
		Target = FindMonster(TargetUid);
		if (!Target)
		{
			return;
		}
	}

	if (!bPlayerDefendsManually)
	{
		// Winged Kuriboh LV10 punishes an attack during the opponent's Battle Phase.
		FDuelCard* Kuriboh = IsTributeLocked() ? nullptr : FindMonsterByName(DefenderSide, TEXT("Winged Kuriboh LV10"));
		if (Kuriboh && Kuriboh->bFaceUp)
		{
			ResolveKuribohLv10(DefenderSide, AttackerSide);
			return;
		}

		// Reactive Trap timing: one defensive Trap per attack.
		if (FDuelCard* Trap = PickAttackTrap(DefenderSide, *Attacker, Target))
		{
			const int32 TrapUid = Trap->Uid;
			OfferResponsesToOpponentTrap(TrapUid,
				[this, AttackerSide, AttackerUid, TargetUid, bDirectAllowed, TrapUid](bool bNegated, bool bRevealed)
				{
					ContinueAttackAfterTrap(AttackerSide, AttackerUid, TargetUid, bDirectAllowed, TrapUid, bNegated, bRevealed);
				});
			return;
		}
	}
	FinishAttack(AttackerSide, AttackerUid, TargetUid);
}

void FDuelEngine::ContinueAttackAfterTrap(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid,
	bool bDirectAllowed, int32 TrapUid, bool bNegated, bool bRevealed)
{
	if (bWinnerSet)
	{
		return;
	}
	const EDuelOwner DefenderSide = Other(AttackerSide);
	FDuelCard* Trap = FindSpellTrap(TrapUid);
	FDuelCard ChainedCopy;
	if (!Trap && !bNegated)
	{
		// Destroyed in the chain: a one-shot Trap still resolves.
		const FDuelCard* Gone = FindCard(TrapUid);
		if (Gone && Gone->IsTrap() && !IsPersistentSpellTrap(*Gone))
		{
			ChainedCopy = *Gone;
			Trap = &ChainedCopy;
		}
	}
	if (bNegated)
	{
		const FString TrapName = Trap ? CardName(*Trap) : FString(TEXT("The Trap"));
		if (Trap)
		{
			DestroySpellTrap(*Trap, true);
		}
		Log(FString::Printf(TEXT("%s is negated."), *TrapName), TEXT("trap"));
	}
	else if (Trap)
	{
		FDuelCard* Attacker = FindMonster(AttackerUid);
		if (!Attacker)
		{
			if (FDuelCard* StillThere = FindSpellTrap(TrapUid))
			{
				if (!IsPersistentSpellTrap(*StillThere)) SendResolvedTrap(StillThere->Uid);
			}
			return;
		}
		FDuelCard* Target = TargetUid > 0 ? FindMonster(TargetUid) : nullptr;
		if (TargetUid > 0 && !Target)
		{
			return;
		}
		if (ResolveAttackTrap(*Trap, DefenderSide, *Attacker, Target, AttackerSide, bRevealed))
		{
			ResetMultiAttackAfterNegation(AttackerUid);
			return;
		}
	}
	FDuelCard* AttackerNow = bWinnerSet ? nullptr : FindMonster(AttackerUid);
	if (!AttackerNow)
	{
		return;
	}
	if (TargetUid == 0 && !CanStillAttackDirectly(*AttackerNow))
	{
		// A Hero Emerges put a monster in the way of a direct attack.
		ReplayAttack(*AttackerNow);
		return;
	}
	int32 FinalTargetUid = TargetUid;
	if (TargetUid > 0 && !FindMonster(TargetUid))
	{
		if (CountMonsters(DefenderSide) > 0 || !bDirectAllowed)
		{
			return;
		}
		FinalTargetUid = 0;
	}
	ContinueAfterPlayerChoices([this, AttackerSide, AttackerUid, FinalTargetUid]() { FinishAttack(AttackerSide, AttackerUid, FinalTargetUid); });
}

void FDuelEngine::ResolveDirectAttack(EDuelOwner AttackerSide, int32 AttackerUid)
{
	FDuelCard* Attacker = FindMonster(AttackerUid);
	if (bWinnerSet || !Attacker)
	{
		return;
	}
	const EDuelOwner DefenderSide = Other(AttackerSide);
	const FString AttackerName = CardName(*Attacker);
	int32 Damage = GetBattleAtk(*Attacker, nullptr);
	if (EffectRuntime)
	{
		Damage = FMath::FloorToInt(Damage * EffectRuntime->GetBattleDamageMultiplier(Attacker->Uid));
	}
	const bool bAsEffect = EffectRuntime && EffectRuntime->DealsEffectDamage(AttackerUid);
	if (!bAsEffect) Damage = ReplaceBattleDamage(Damage, AttackerUid, DefenderSide);
	const int32 LpBefore = GetSide(DefenderSide).LP;
	if (bAsEffect) InflictDamage(DefenderSide, Damage, AttackerName);
	else InflictBattleDamage(DefenderSide, Damage, AttackerName);
	SideRef(AttackerSide).DirectDamageDealt = FMath::Max(0, LpBefore - GetSide(DefenderSide).LP);
	if (EffectRuntime && !bAsEffect && !bWinnerSet && GetSide(DefenderSide).LP < LpBefore)
	{
		if (FDuelCard* StillAttacker = FindMonster(AttackerUid))
		{
			EffectRuntime->OnBattleDamage(DefenderSide, LpBefore - GetSide(DefenderSide).LP, *StillAttacker, nullptr, true);
		}
	}
	if (FDuelCard* StillAttacker = FindMonster(AttackerUid))
	{
		if (!bWinnerSet)
		{
			AfterAttack(*StillAttacker);
		}
	}
	CheckWinner();
	AnswerAttackResult();
}

void FDuelEngine::FinishAttack(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid)
{
	if (bWinnerSet)
	{
		return;
	}
	FDuelCard* Attacker = FindMonster(AttackerUid);
	if (!Attacker)
	{
		return;
	}
	FDuelCard* Target = TargetUid > 0 ? FindMonster(TargetUid) : nullptr;
	if (TargetUid > 0 && !Target)
	{
		return;
	}
	if (!Target)
	{
		// A direct attack has a Damage Step too (Injection Fairy Lily).
		const FDuelCard DirectAttacker = *Attacker;
		BattleAttackerUid = AttackerUid;
		if (EffectRuntime) EffectRuntime->OnDamageStep(*Attacker, nullptr);
		ContinueAfterPlayerChoices([this, AttackerSide, AttackerUid, DirectAttacker]()
		{
			if (bWinnerSet) return;
			RunDamageStepWindow(AttackerSide, 0, [this, AttackerSide, AttackerUid, DirectAttacker]()
			{
				ResolveDirectAttack(AttackerSide, AttackerUid);
				if (EffectRuntime && !bWinnerSet) EffectRuntime->OnDamageStepEnd(DirectAttacker, nullptr);
				BattleAttackerUid = 0;
			});
		});
		return;
	}

	const FDuelCard AttackerCopy = *Attacker;
	const FDuelCard TargetCopy = *Target;
	const bool bWasFaceDown = !Target->bFaceUp;
	BattleAttackerUid = AttackerUid;
	BattleTargetUid = TargetUid;
	BattleFlippedUid = bWasFaceDown ? TargetUid : 0;
	const bool bGoesOn = OpenDamageStep(*Attacker, Target);
	// An effect offered in the Damage Step counts for this battle, so the
	// damage waits until the player has answered.
	ContinueAfterPlayerChoices([this, bGoesOn, AttackerSide, AttackerUid, TargetUid, bWasFaceDown, AttackerCopy, TargetCopy]()
	{
		RunDamageStepWindow(AttackerSide, bGoesOn ? 0 : 2, [this, bGoesOn, AttackerUid, TargetUid, bWasFaceDown, AttackerCopy, TargetCopy]()
		{
			if (bGoesOn && EffectRuntime && !bWinnerSet)
			{
				FDuelCard* AttackerNow = FindMonster(AttackerUid);
				FDuelCard* TargetNow = FindMonster(TargetUid);
				if (AttackerNow && TargetNow) EffectRuntime->OnDamageCalculated(*AttackerNow, TargetNow);
			}
			ContinueAfterPlayerChoices([this, bGoesOn, AttackerUid, TargetUid, bWasFaceDown, AttackerCopy, TargetCopy]()
			{
				if (bGoesOn) ResolveBattle(AttackerUid, TargetUid, bWasFaceDown);
				if (EffectRuntime && !bWinnerSet)
				{
					EffectRuntime->OnDamageStepEnd(AttackerCopy, &TargetCopy);
					EffectRuntime->DestroyDoomedBattlers(AttackerCopy, TargetCopy);
				}
				BattleAttackerUid = 0;
				BattleTargetUid = 0;
				BattleFlippedUid = 0;
				CheckWinner();
				OfferOwnTurnResponses();
				AnswerAttackResult();
			});
		});
	});
}

void FDuelEngine::AnswerAttackResult()
{
	// Cards that answer the damage an attack just did (Inferno Tempest, Sebek's Blessing).
	if (bWinnerSet || !EffectRuntime || Phase != EDuelPhase::Battle || HasPendingChoiceFor(EDuelOwner::Player)) return;
	constexpr int32 HeavyDamage = 4000;
	if (ActiveSide == EDuelOwner::Opponent && Player.BattleDamageTaken >= HeavyDamage)
	{
		OpenPhaseResponseWindow(EDuelTimingWindow::Battle, TEXT("You took heavy battle damage."));
	}
	if (Opponent.BattleDamageTaken >= HeavyDamage || Opponent.DirectDamageDealt > 0) AiAnswerAttackResult();
}

void FDuelEngine::OfferOwnTurnResponses()
{
	// During the opponent's turn the AI loop offers these between its steps.
	if (bWinnerSet || ActiveSide != EDuelOwner::Player || !EffectRuntime
		|| (EffectRuntime->GetDeferredResponseCount() == 0 && !HasPendingChoice()))
	{
		return;
	}
	ContinueAfterPlayerChoices([this]() { OfferDeferredScriptResponses(); });
}

FDuelCard* FDuelEngine::PickAttackTrap(EDuelOwner Defender, FDuelCard& Attacker, FDuelCard* Target)
{
	if (EffectRuntime && (EffectRuntime->IsTrapActivationLocked(Defender)
		|| EffectRuntime->AreAttackResponsesLocked(Attacker.Uid)))
	{
		return nullptr;
	}
	FDuelSide& DefenderSide = SideRef(Defender);
	const int32 Incoming = GetBattleAtk(Attacker, Target);
	const bool bLethal = Incoming >= DefenderSide.LP;
	const int32 Attackers = CountMonsters(Attacker.Controller);

	FDuelCard* Mirror = nullptr;
	FDuelCard* Cylinder = nullptr;
	FDuelCard* Negate = nullptr;
	FDuelCard* Hero = nullptr;
	for (FDuelCard& Spell : DefenderSide.Spells)
	{
		if (!Spell.IsValid() || Spell.bFaceUp || IsSetTooRecently(Spell))
		{
			continue;
		}
		if (!IsAutomaticTrapTimingAllowed(Spell, EDuelTimingWindow::ResponseToAttack))
		{
			continue;
		}
		if (IsName(Spell, TEXT("Mirror Force"))) Mirror = &Spell;
		else if (IsName(Spell, TEXT("Magic Cylinder"))) Cylinder = &Spell;
		else if (IsName(Spell, TEXT("Negate Attack"))) Negate = &Spell;
		else if (IsName(Spell, TEXT("A Hero Emerges"))) Hero = &Spell;
	}
	if (Mirror && (Attackers >= 2 || bLethal || Incoming >= 1900)) return Mirror;
	if (Cylinder && (bLethal || Incoming >= 1500)) return Cylinder;
	if (Negate && (bLethal || CountMonsters(Defender) == 0 || Incoming >= 2000)) return Negate;
	if (Hero && CountMonsters(Defender) == 0
		&& DefenderSide.Hand.ContainsByPredicate([](const FDuelCard& C) { return C.IsMonster(); }))
	{
		return Hero;
	}
	return nullptr;
}

bool FDuelEngine::ResolveAttackTrap(FDuelCard& Trap, EDuelOwner Defender, FDuelCard& Attacker, FDuelCard*& Target,
	EDuelOwner AttackerSide, bool bRevealed)
{
	const int32 TrapUid = Trap.Uid;
	const FString TrapName = CardName(Trap);
	if (!bRevealed)
	{
		RevealActivatedTrap(Trap, Defender);
	}
	Trap.bFaceUp = true;

	if (TrapName == TEXT("Mirror Force"))
	{
		TArray<int32> Attackers;
		for (const FDuelCard& Monster : SideRef(AttackerSide).Monsters)
		{
			if (Monster.IsValid() && Monster.bFaceUp && Monster.Position == EDuelPosition::Attack)
			{
				Attackers.Add(Monster.Uid);
			}
		}
		BeginDestroyGroup();
		for (int32 Uid : Attackers)
		{
			if (bWinnerSet)
			{
				break;
			}
			if (FDuelCard* Monster = FindMonster(Uid))
			{
				DestroyMonster(*Monster, false, nullptr, false, TEXT("Mirror Force"));
			}
		}
		EndDestroyGroup();
		Log(TEXT("Mirror Force destroys all Attack Position monsters."), TEXT("trap"));
		if (FDuelCard* StillThere = FindSpellTrap(TrapUid))
		{
			if (!IsPersistentSpellTrap(*StillThere)) SendResolvedTrap(StillThere->Uid);
		}
		return true;
	}
	if (TrapName == TEXT("Magic Cylinder"))
	{
		const int32 Damage = GetAtk(Attacker);
		Log(FString::Printf(TEXT("Magic Cylinder burns %s for %d."), *SideRef(AttackerSide).Name, Damage), TEXT("trap"));
		InflictDamage(AttackerSide, Damage, TEXT("Magic Cylinder"));
		if (FDuelCard* StillThere = FindSpellTrap(TrapUid)) SendResolvedTrap(StillThere->Uid);
		return true;
	}
	if (TrapName == TEXT("Negate Attack"))
	{
		Log(TEXT("Negate Attack ends the Battle Phase."), TEXT("trap"));
		EmitVisual(EDuelVisualEventType::PhaseChange, AttackerSide, nullptr, 0, TEXT("ATTACK NEGATED"));
		EndBattlePhaseByEffect();
		if (FDuelCard* StillThere = FindSpellTrap(TrapUid)) SendResolvedTrap(StillThere->Uid);
		return true;
	}
	if (TrapName == TEXT("A Hero Emerges"))
	{
		FDuelSide& DefenderSide = SideRef(Defender);
		if (DefenderSide.Hand.Num() > 0)
		{
			const int32 Index = Random.RandRange(0, DefenderSide.Hand.Num() - 1);
			FDuelCard Revealed = DefenderSide.Hand[Index];
			RemoveFromZone(Revealed, Revealed.Uid);
			if (Revealed.IsMonster() && CanBeSpecialSummonedByEffect(Revealed) && EmptyMonsterZone(Defender) != INDEX_NONE)
			{
				if (PlaceMonster(Defender, Revealed, true, EDuelPosition::Attack))
				{
					Log(FString::Printf(TEXT("A Hero Emerges reveals %s and Special Summons it."), *CardName(Revealed)), TEXT("trap"));
					ChooseSummonPosition(Defender, Revealed.Uid, [this](FDuelCard& Placed) { OnSummon(Placed, true); });
				}
				else
				{
					MoveToGrave(Revealed, TEXT("A Hero Emerges"), false);
				}
			}
			else
			{
				EmitVisual(EDuelVisualEventType::Effect, Defender, &Revealed, 0, TEXT("A HERO EMERGES: SENT TO GRAVE"));
				MoveToGrave(Revealed, TEXT("A Hero Emerges"), false);
				Log(FString::Printf(TEXT("A Hero Emerges reveals %s and sends it to the Graveyard."), *CardName(Revealed)), TEXT("trap"));
			}
		}
		if (FDuelCard* StillThere = FindSpellTrap(TrapUid)) SendResolvedTrap(StillThere->Uid);
		return false;
	}

	if (FDuelCard* StillThere = FindSpellTrap(TrapUid)) SendResolvedTrap(StillThere->Uid);
	return false;
}

bool FDuelEngine::OpenDamageStep(FDuelCard& Attacker, FDuelCard* Target)
{
	const bool bWasFaceDown = !Target->bFaceUp;
	if (bWasFaceDown)
	{
		Target->bFaceUp = true;
		Target->Position = EDuelPosition::Defense;
		// Its continuous effects count from the moment it is turned over.
		if (EffectRuntime) EffectRuntime->RecomputeContinuous();
	}

	// Sasuke Samurai cuts down a face-down monster without flipping it.
	if (IsName(Attacker, TEXT("Sasuke Samurai")) && bWasFaceDown)
	{
		Log(FString::Printf(TEXT("Sasuke Samurai destroys %s without flipping it."), *CardName(*Target)), TEXT("effect"));
		Target->bFaceUp = false;
		const int32 SasukeUid = Attacker.Uid;
		DestroyMonster(*Target, true, &Attacker, bWasFaceDown, TEXT("Sasuke Samurai"));
		if (bWinnerSet)
		{
			return false;
		}
		if (FDuelCard* SasukeNow = FindMonster(SasukeUid))
		{
			AfterAttack(*SasukeNow);
		}
		return false;
	}
	if (EffectRuntime) EffectRuntime->OnDamageStep(Attacker, Target);
	return !bWinnerSet;
}

void FDuelEngine::ResolveBattle(int32 AttackerUid, int32 TargetUid, bool bWasFaceDown)
{
	FDuelCard* AttackerCard = FindMonster(AttackerUid);
	if (bWinnerSet || !AttackerCard)
	{
		return;
	}
	FDuelCard& Attacker = *AttackerCard;
	FDuelCard* Target = FindMonster(TargetUid);
	if (!Target)
	{
		// The attack was still declared, so multi-attack and
		// post-attack position changes must still run.
		AfterAttack(Attacker);
		return;
	}
	const EDuelOwner AttackerSide = Attacker.Controller;
	const EDuelOwner DefenderSide = Other(AttackerSide);
	const int32 AttackerAtk = GetBattleAtk(Attacker, Target);
	const int32 TargetAtk = GetAtk(*Target);
	const int32 TargetDef = GetDef(*Target);
	const bool bTargetDefense = Target->Position == EDuelPosition::Defense;

	bool bDestroyTarget = false;
	bool bDestroyAttacker = false;
	int32 DamageToDefender = 0;
	int32 DamageToAttacker = 0;

	const bool bPiercing = IsName(Attacker, TEXT("Spear Dragon"))
		|| (EffectRuntime && EffectRuntime->HasPiercing(Attacker.Uid));

	if (!bTargetDefense)
	{
		if (AttackerAtk > TargetAtk)
		{
			bDestroyTarget = true;
			DamageToDefender = AttackerAtk - TargetAtk;
		}
		else if (AttackerAtk < TargetAtk)
		{
			bDestroyAttacker = true;
			DamageToAttacker = TargetAtk - AttackerAtk;
		}
		else if (AttackerAtk > 0)
		{
			// Kaiser Glider cannot be destroyed by a battle with equal ATK. That
			// protection applies only to Kaiser Glider itself; the other monster
			// is still destroyed. Two Kaiser Gliders simply bounce off each other.
			const bool bAttackerKaiser = IsName(Attacker, TEXT("Kaiser Glider"));
			const bool bTargetKaiser = IsName(*Target, TEXT("Kaiser Glider"));
			if (bAttackerKaiser && bTargetKaiser)
			{
				Log(TEXT("Both Kaiser Gliders survive the battle."), TEXT("effect"));
			}
			else if (bTargetKaiser)
			{
				Log(TEXT("Kaiser Glider survives the battle; its attacker is destroyed."), TEXT("effect"));
				bDestroyAttacker = true;
			}
			else if (bAttackerKaiser)
			{
				Log(TEXT("Kaiser Glider survives the battle; its target is destroyed."), TEXT("effect"));
				bDestroyTarget = true;
			}
			else
			{
				// Kishido Spirit keeps its side's monsters alive in a draw.
				bDestroyTarget = !HasFaceUpCard(DefenderSide, TEXT("Kishido Spirit"));
				bDestroyAttacker = !HasFaceUpCard(AttackerSide, TEXT("Kishido Spirit"));
			}
		}
	}
	else
	{
		if (AttackerAtk > TargetDef)
		{
			bDestroyTarget = true;
			if (bPiercing) DamageToDefender = AttackerAtk - TargetDef;
		}
		else if (AttackerAtk < TargetDef)
		{
			DamageToAttacker = TargetDef - AttackerAtk;
		}
	}

	// Five-Headed Dragon cannot be damaged or destroyed by battles with its
	// protected attributes.  Its controller still takes no battle damage, but
	// the opposing monster can still be destroyed by F.G.D.
	auto IsFgdProof = [](const FDuelCard& Card)
	{
		return Card.HasAttribute(TEXT("EARTH")) || Card.HasAttribute(TEXT("WATER")) || Card.HasAttribute(TEXT("FIRE"))
			|| Card.HasAttribute(TEXT("WIND")) || Card.HasAttribute(TEXT("DARK"));
	};
	if (IsName(Attacker, TEXT("F.G.D.")) && IsFgdProof(*Target))
	{
		DamageToAttacker = 0;
		bDestroyAttacker = false;
	}
	if (IsName(*Target, TEXT("F.G.D.")) && IsFgdProof(Attacker))
	{
		DamageToDefender = 0;
		bDestroyTarget = false;
	}

	// Both sides take battle damage through the same redirect/zero/multiplier
	// pipeline.  SourceUid is the monster that dealt the damage, ReceiverCardUid
	// is the monster that took it; OnBattleDamage must report both correctly.
	ApplyBattleDamage(DefenderSide, DamageToDefender, AttackerUid, TargetUid);
	ApplyBattleDamage(AttackerSide, DamageToAttacker, TargetUid, AttackerUid);
	if (bWinnerSet)
	{
		// Lethal battle damage is final; do not resolve FLIP effects or the
		// destruction follow-ups after the result screen has been decided.
		return;
	}

	// Flip effects resolve after the damage step but before the card leaves the field.
	const bool bFlipNegated = bDestroyTarget && EffectRuntime && EffectRuntime->NegatesFlipVictims(AttackerUid);
	if (bWasFaceDown && !bFlipNegated && FindMonster(TargetUid))
	{
		TriggerFlipEffect(*FindMonster(TargetUid), DefenderSide);
	}
	if (bWinnerSet)
	{
		return;
	}

	if (bDestroyTarget)
	{
		FDuelCard* TargetNow = FindMonster(TargetUid);
		if (TargetNow)
		{
			const FDuelCard Fallen = *TargetNow;
			if (DestroyMonster(*TargetNow, true, FindMonster(AttackerUid), bWasFaceDown, TEXT("battle"))) AfterBattleKill(AttackerUid, Fallen);
		}
	}

	if (bWinnerSet)
	{
		// A destruction follow-up (Flame Wingman, Inferno, Yomi Ship, ...) can
		// end the duel.  Do not destroy the attacker or run post-attack
		// position changes for a duel that is already over.
		return;
	}

	if (bDestroyAttacker)
	{
		FDuelCard* AttackerNow = FindMonster(AttackerUid);
		if (AttackerNow)
		{
			const FDuelCard Fallen = *AttackerNow;
			if (DestroyMonster(*AttackerNow, true, FindMonster(TargetUid), false, TEXT("battle"))) AfterBattleKill(TargetUid, Fallen);
		}
	}

	if (bWinnerSet)
	{
		return;
	}

	if (FDuelCard* AttackerNow = FindMonster(AttackerUid))
	{
		AfterAttack(*AttackerNow);
	}
}

void FDuelEngine::AfterBattleKill(int32 KillerUid, const FDuelCard& Fallen)
{
	const FDuelCard* Killer = bWinnerSet ? nullptr : FindMonster(KillerUid);
	if (!Killer) return;
	const EDuelOwner Loser = Fallen.Controller;
	const bool bInGrave = SideRef(Fallen.Owner).Graveyard.ContainsByPredicate([&Fallen](const FDuelCard& C) { return C.Uid == Fallen.Uid; });
	const bool bFallenNegated = EffectRuntime && EffectRuntime->NegatesBattleVictims(KillerUid);
	if (bInGrave && (IsName(*Killer, TEXT("Elemental Hero Flame Wingman")) || IsName(*Killer, TEXT("Elemental Hero Shining Flare Wingman"))))
	{
		InflictDamage(Loser, Fallen.Data.Atk, CardName(*Killer));
	}
	else if (bInGrave && IsName(*Killer, TEXT("Inferno")))
	{
		InflictDamage(Loser, 1500, TEXT("Inferno"));
	}
	else if (IsName(*Killer, TEXT("Fenrir")))
	{
		++SideRef(Loser).SkipDraws;
		Log(FString::Printf(TEXT("Fenrir makes %s skip the next Draw Phase."), *SideRef(Loser).Name), TEXT("effect"));
	}
	FDuelCard* Doomed = bWinnerSet || !bInGrave || bFallenNegated || !IsName(Fallen, TEXT("Yomi Ship")) ? nullptr : FindMonster(KillerUid);
	if (Doomed)
	{
		Log(TEXT("Yomi Ship destroys the monster that destroyed it."), TEXT("effect"));
		DestroyMonster(*Doomed, false, nullptr, false, TEXT("Yomi Ship"));
	}
}

void FDuelEngine::ApplyBattleDamage(EDuelOwner Receiver, int32 Amount, int32 SourceUid, int32 ReceiverCardUid)
{
	if (Amount <= 0)
	{
		return;
	}
	if (EffectRuntime)
	{
		EDuelOwner Redirected = Receiver;
		if (EffectRuntime->ShouldRedirectBattleDamage(ReceiverCardUid, Receiver, Redirected))
		{
			Receiver = Redirected;
		}
		if (EffectRuntime->IsBattleDamageZeroFor(ReceiverCardUid))
		{
			Amount = 0;
		}
		Amount = FMath::FloorToInt(Amount * EffectRuntime->GetBattleDamageMultiplier(SourceUid));
	}
	if (EffectRuntime && Amount > 0 && EffectRuntime->DealsEffectDamage(SourceUid))
	{
		const FDuelCard* Dealer = FindMonster(SourceUid);
		InflictDamage(Receiver, Amount, Dealer ? CardName(*Dealer) : FString(TEXT("battle")));
		return;
	}
	Amount = ReplaceBattleDamage(Amount, SourceUid, Receiver);
	if (Amount <= 0)
	{
		return;
	}
	const int32 LpBefore = GetSide(Receiver).LP;
	// "Any damage you receive from the attacking monster is also inflicted on your opponent" (Relinquished).
	const FDuelCard* Sharer = FindMonster(ReceiverCardUid);
	const bool bShared = Sharer && Sharer->Controller == Receiver && SourceUid == BattleAttackerUid
		&& EffectRuntime && EffectRuntime->SharesBattleDamage(ReceiverCardUid);
	const FString SharedBy = bShared ? CardName(*Sharer) : FString();
	InflictBattleDamage(Receiver, Amount, TEXT("battle"));
	const int32 LpAfter = GetSide(Receiver).LP;
	if (EffectRuntime && !bWinnerSet && LpAfter < LpBefore)
	{
		if (FDuelCard* SourceNow = FindMonster(SourceUid))
		{
			EffectRuntime->OnBattleDamage(Receiver, LpBefore - GetSide(Receiver).LP,
				*SourceNow, FindMonster(ReceiverCardUid), false);
		}
		if (!bWinnerSet && bShared) InflictDamage(Other(Receiver), LpBefore - LpAfter, SharedBy);
	}
}

void FDuelEngine::AfterAttack(FDuelCard& Attacker)
{
	if (IsName(Attacker, TEXT("Spear Dragon")) && Attacker.bFaceUp)
	{
		Attacker.Position = EDuelPosition::Defense;
		Log(TEXT("Spear Dragon changes to Defense Position after attacking."), TEXT("effect"));
		EmitVisual(EDuelVisualEventType::Position, Attacker.Controller, &Attacker, 0, TEXT("SPEAR DRAGON: DEFENSE"));
	}
	if (IsName(Attacker, TEXT("Mermaid Knight")) && HasUmi(Attacker.Controller) && Attacker.AttacksUsed < 2)
	{
		Attacker.bHasAttacked = false;
	}
	if (Attacker.ExtraAttacks > 0 && Attacker.AttacksUsed <= 1)
	{
		Attacker.bHasAttacked = false;
	}
	if (EffectRuntime && EffectRuntime->HasExtraAttack(Attacker.Uid) && Attacker.AttacksUsed <= 1)
	{
		Attacker.bHasAttacked = false;
	}
}

void FDuelEngine::TriggerEndPhaseEffects(EDuelOwner TurnSide)
{
	if (bWinnerSet)
	{
		return;
	}
	if (const int32 Debt = SideRef(TurnSide).EndPhaseDamage)
	{
		SideRef(TurnSide).EndPhaseDamage = 0;
		InflictDamage(TurnSide, Debt, TEXT("Power Bond"));
		if (bWinnerSet)
		{
			return;
		}
	}
	// Garuda the Wind Spirit acts during the End Phase of its controller's
	// opponent, so the Garuda belongs to the side that is *not* ending its turn.
	const TArray<FDuelCard> Monsters = SideRef(Other(TurnSide)).Monsters;
	for (const FDuelCard& Garuda : Monsters)
	{
		if (Garuda.IsValid() && Garuda.bFaceUp && IsName(Garuda, TEXT("Garuda the Wind Spirit"))) OfferPositionChange(Garuda, TurnSide);
	}
}

void FDuelEngine::OfferPositionChange(const FDuelCard& Source, EDuelOwner Victim)
{
	TArray<int32> Uids;
	for (const FDuelCard& Card : SideRef(Victim).Monsters) if (Card.IsValid() && Card.bFaceUp) Uids.Add(Card.Uid);
	const FDuelCard* Best = ChooseMonster(Victim, [](const FDuelCard& Card) { return Card.bFaceUp && Card.Position == EDuelPosition::Attack; }, true);
	if (!Best) Best = ChooseMonster(Victim, [](const FDuelCard& Card) { return Card.bFaceUp; }, true);
	const FString Name = Source.Data.Name;
	const EDuelOwner Controller = Source.Controller;
	ChooseCardsFor(Controller, Source, FString::Printf(TEXT("Choose a monster whose battle position %s changes."), *Name), Uids, 1,
		{ Best ? Best->Uid : 0 }, [this, Name, Controller](const TArray<int32>& Picked)
		{
			FDuelCard* Target = Picked.Num() > 0 ? FindMonster(Picked[0]) : nullptr;
			if (!Target || !Target->bFaceUp) return;
			const bool bAttack = Target->Position != EDuelPosition::Attack;
			Target->Position = bAttack ? EDuelPosition::Attack : EDuelPosition::Defense;
			Target->PositionChangedTurn = TurnNumber;
			Log(FString::Printf(TEXT("%s changes %s to %s Position."), *Name, *CardName(*Target), bAttack ? TEXT("Attack") : TEXT("Defense")), TEXT("effect"));
			EmitVisual(EDuelVisualEventType::Position, Controller, Target, 0, bAttack ? TEXT("ATTACK") : TEXT("DEFENSE"));
			if (EffectRuntime) EffectRuntime->RecomputeContinuous();
		}, true);
}

void FDuelEngine::TriggerSummonTraps(FDuelCard& Summoned, bool bNormalSummon)
{
	if (bWinnerSet)
	{
		return;
	}
	const EDuelOwner DefenderSide = Other(Summoned.Controller);
	if (DefenderSide == EDuelOwner::Player && UsesPlayerResponseWindows())
	{
		// The player decides whether a Set Trap answers the opponent's summon.
		OpenSummonResponseWindow(Summoned.Uid, bNormalSummon);
		return;
	}
	if (Summoned.Controller == EDuelOwner::Player && UsesPlayerResponseWindows()
		&& OpenSummonResponseWindow(Summoned.Uid, bNormalSummon))
	{
		// The player answers their own Summon first; then it is the opponent's turn to answer.
		ContinueAfterPlayerChoices([this, Uid = Summoned.Uid, bNormalSummon]()
		{
			if (FDuelCard* Live = FindMonster(Uid)) AiAnswerSummon(*Live, bNormalSummon);
		});
		return;
	}
	AiAnswerSummon(Summoned, bNormalSummon);
}

void FDuelEngine::AiAnswerSummon(FDuelCard& Summoned, bool bNormalSummon)
{
	if (bWinnerSet) return;
	const EDuelOwner DefenderSide = Other(Summoned.Controller);
	if (EffectRuntime && (EffectRuntime->IsTrapActivationLocked(DefenderSide)
		|| (bNormalSummon && EffectRuntime->AreSummonResponsesLocked(Summoned.Uid))))
	{
		return;
	}
	FDuelSide& Defender = SideRef(DefenderSide);
	FDuelCard* TrapHole = nullptr;
	FDuelCard* Torrential = nullptr;
	for (FDuelCard& Spell : Defender.Spells)
	{
		if (!Spell.IsValid() || Spell.bFaceUp || IsSetTooRecently(Spell)) continue;
		if (!IsAutomaticTrapTimingAllowed(Spell, EDuelTimingWindow::ResponseToSummon)) continue;
		if (IsName(Spell, TEXT("Trap Hole"))) TrapHole = &Spell;
		else if (IsName(Spell, TEXT("Torrential Tribute"))) Torrential = &Spell;
	}
	const int32 SummonedUid = Summoned.Uid;
	int32 TrapUid = 0;
	if (TrapHole && bNormalSummon && Summoned.bFaceUp && GetAtk(Summoned) >= 1000)
	{
		TrapUid = TrapHole->Uid;
	}
	else if (Torrential)
	{
		const int32 SummonControllerCount = CountMonsters(Summoned.Controller);
		const int32 DefenderCount = CountMonsters(DefenderSide);
		if (SummonControllerCount >= 2 || GetAtk(Summoned) >= 2000 || DefenderCount == 0)
		{
			TrapUid = Torrential->Uid;
		}
	}
	if (TrapUid == 0)
	{
		return;
	}
	OfferResponsesToOpponentTrap(TrapUid, [this, TrapUid, SummonedUid](bool bNegated, bool bRevealed)
	{
		if (bWinnerSet)
		{
			return;
		}
		if (bNegated)
		{
			FString TrapName = TEXT("The Trap");
			if (FDuelCard* Negated = FindSpellTrap(TrapUid))
			{
				TrapName = CardName(*Negated);
				DestroySpellTrap(*Negated, true);
			}
			Log(FString::Printf(TEXT("%s is negated."), *TrapName), TEXT("trap"));
			return;
		}
		ResolveLegacySummonTrap(TrapUid, SummonedUid, bRevealed);
	});
}

// ---------------------------------------------------------------------------
// Destruction, equips, damage
// ---------------------------------------------------------------------------

void FDuelEngine::TriggerFlipEffect(FDuelCard& Card, EDuelOwner Side)
{
	if (bWinnerSet || !Card.IsValid() || !Card.bFaceUp)
	{
		return;
	}
	const FString Name = Card.Data.Name;
	const int32 CardUid = Card.Uid;
	EDuelOwner OpponentSide = Other(Side);
	if (EffectRuntime && EffectRuntime->IsFlipEffectNegated() && AiHasFlipEffect(Card))
	{
		Log(FString::Printf(TEXT("The Flip Effect of %s is negated."), *Name), TEXT("effect"));
		return;
	}
	if (!bMonsterEffectUncontested)
	{
		EmitVisual(EDuelVisualEventType::Effect, Side, &Card, 0, Name);
		if (EffectRuntime)
		{
			EffectRuntime->OnFlip(Card);
			// OnFlip may remove the card; use the captured uid rather than the
			// reference, whose slot can be cleared or reused.
			if (bWinnerSet || !FindMonster(CardUid))
			{
				return;
			}
		}
		// Scripted Flip Effects are contested where the script starts.
		if (EffectRuntime && !EffectRuntime->HasScriptTrigger(Card.Data.Id, EDEffectTrigger::OnFlip) && AiHasFlipEffect(Card)
			&& OfferMonsterNegation(Card, [this, CardUid, Side](bool bNegated)
				{
					FDuelCard* Live = bNegated ? nullptr : FindMonster(CardUid);
					if (!Live) return;
					bMonsterEffectUncontested = true;
					TriggerFlipEffect(*Live, Side);
					bMonsterEffectUncontested = false;
				}))
		{
			return;
		}
	}

	if (Name == TEXT("Man-Eater Bug"))
	{
		TArray<int32> Uids;
		for (EDuelOwner FieldSide : { OpponentSide, Side })
		{
			for (const FDuelCard& Monster : SideRef(FieldSide).Monsters)
			{
				if (Monster.IsValid()) Uids.Add(Monster.Uid);
			}
		}
		const FDuelCard* Best = ChooseMonster(OpponentSide, [](const FDuelCard&) { return true; }, true);
		ChooseCardsFor(Side, Card, TEXT("Choose a monster to destroy with Man-Eater Bug."), Uids, 1,
			{ Best ? Best->Uid : 0 }, [this](const TArray<int32>& Picked)
			{
				if (FDuelCard* Target = Picked.Num() > 0 ? FindMonster(Picked[0]) : nullptr)
				{
					Log(TEXT("Man-Eater Bug destroys a monster."), TEXT("effect"));
					DestroyMonster(*Target, false, nullptr, false, TEXT("Man-Eater Bug"));
				}
			});
	}
	else if (Name == TEXT("Penguin Soldier"))
	{
		TArray<int32> Uids;
		TArray<int32> Defaults;
		for (EDuelOwner FieldSide : { OpponentSide, Side })
		{
			for (const FDuelCard& Monster : SideRef(FieldSide).Monsters)
			{
				if (!Monster.IsValid()) continue;
				Uids.Add(Monster.Uid);
				if (FieldSide == OpponentSide) Defaults.Add(Monster.Uid);
			}
		}
		Defaults.Sort([this](int32 A, int32 B) { return GetAtk(*FindMonster(A)) > GetAtk(*FindMonster(B)); });
		ChooseCardsFor(Side, Card, TEXT("Choose up to 2 monsters to return to the hand with Penguin Soldier."), Uids, 2, Defaults,
			[this](const TArray<int32>& Picked)
			{
				for (int32 Uid : Picked)
				{
					FDuelCard Copy;
					if (!FindMonster(Uid) || !RemoveFromZone(Copy, Uid)) continue;
					CleanupEquips(Copy);
					Log(FString::Printf(TEXT("Penguin Soldier returns %s to the hand."), *PublicCardName(Copy)), TEXT("effect"));
					MoveToHand(Copy);
				}
			}, true);
	}
	else if (Name == TEXT("Hane-Hane") || Name == TEXT("Gale Lizard"))
	{
		TArray<int32> Uids;
		for (EDuelOwner FieldSide : { OpponentSide, Side })
		{
			if (FieldSide == Side && Name == TEXT("Gale Lizard")) continue;
			for (const FDuelCard& Monster : SideRef(FieldSide).Monsters)
			{
				if (Monster.IsValid()) Uids.Add(Monster.Uid);
			}
		}
		const FDuelCard* Best = ChooseMonster(OpponentSide, [](const FDuelCard&) { return true; }, true);
		ChooseCardsFor(Side, Card, FString::Printf(TEXT("Choose a monster to return to the hand with %s."), *Name), Uids, 1,
			{ Best ? Best->Uid : 0 }, [this, Name](const TArray<int32>& Picked)
		{
			const int32 TargetUid = Picked.Num() > 0 && FindMonster(Picked[0]) ? Picked[0] : 0;
			FDuelCard Copy;
			if (TargetUid != 0 && RemoveFromZone(Copy, TargetUid))
			{
				CleanupEquips(Copy);
				Log(FString::Printf(TEXT("%s returns %s to the hand."), *Name, *PublicCardName(Copy)), TEXT("effect"));
				MoveToHand(Copy);
			}
		});
	}
	else if (Name == TEXT("Needle Worm"))
	{
		Log(TEXT("Needle Worm mills the top 5 cards of the opponent's Deck."), TEXT("effect"));
		Mill(OpponentSide, 5);
	}
	else if (Name == TEXT("Magician of Faith"))
	{
		TArray<int32> Uids;
		int32 Best = 0;
		for (const FDuelCard& GraveCard : SideRef(Side).Graveyard)
		{
			if (!GraveCard.IsSpell()) continue;
			Uids.Add(GraveCard.Uid);
			const FDuelCard* Current = FindCard(Best);
			if (!Current || AiCardValue(GraveCard) > AiCardValue(*Current)) Best = GraveCard.Uid;
		}
		ChooseCardsFor(Side, Card, TEXT("Choose a Spell Card to return to your hand with Magician of Faith."), Uids, 1, { Best },
			[this, Side](const TArray<int32>& Picked)
			{
				FDuelCard Copy;
				if (Picked.Num() == 0 || !RemoveFromZone(Copy, Picked[0])) return;
				EmitVisual(EDuelVisualEventType::Search, Side, &Copy, 0, TEXT("MAGICIAN OF FAITH"));
				SideRef(Side).Hand.Add(Copy);
				Log(FString::Printf(TEXT("Magician of Faith returns %s to the hand."), *CardName(Copy)), TEXT("effect"));
			});
	}
	else if (Name == TEXT("Princess of Tsurugi"))
	{
		int32 Count = 0;
		for (const FDuelCard& Spell : SideRef(OpponentSide).Spells)
		{
			if (Spell.IsValid()) ++Count;
		}
		if (SideRef(OpponentSide).Field.IsValid()) ++Count;
		if (Count > 0)
		{
			InflictDamage(OpponentSide, Count * 500, TEXT("Princess of Tsurugi"));
		}
	}
	else if (Name == TEXT("Lady Assailant of Flames") && SideRef(Side).Deck.Num() >= 3)
	{
		Log(TEXT("Lady Assailant of Flames banishes the top 3 cards of your Deck."), TEXT("effect"));
		BanishTop(Side, 3);
		InflictDamage(OpponentSide, 800, TEXT("Lady Assailant of Flames"));
	}
	else if (Name == TEXT("Cyber Jar"))
	{
		Log(TEXT("Cyber Jar destroys all monsters and both players pick up 5 cards."), TEXT("effect"));
		DestroyAllMonsters(TEXT("Cyber Jar"));
		if (bWinnerSet)
		{
			return;
		}
		for (EDuelOwner PickSide : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			TArray<FDuelCard> Picked;
			FDuelSide& State = SideRef(PickSide);
			for (int32 I = 0; I < 5 && State.Deck.Num() > 0; ++I)
			{
				Picked.Add(State.Deck.Pop());
			}
			for (const FDuelCard& PickedCard : Picked)
			{
				// Picked cards were popped from the Deck and are not in a zone
				// yet.  Place the local copy directly; RemoveFromZone would fail
				// and silently discard the card.
				bool bSummoned = false;
				if (PickedCard.IsMonster() && CanBeSpecialSummonedByEffect(PickedCard)
					&& GetEffectiveLevel(PickedCard) <= 4 && EmptyMonsterZone(PickSide) != INDEX_NONE)
				{
					bSummoned = PlaceMonster(PickSide, PickedCard, false, EDuelPosition::Defense);
					if (bSummoned) ChooseCyberJarPosition(PickSide, PickedCard.Uid);
				}
				if (!bSummoned)
				{
					State.Hand.Add(PickedCard);
				}
			}
		}
	}
}

void FDuelEngine::ChooseCyberJarPosition(EDuelOwner Side, int32 Uid)
{
	FDuelCard* Picked = FindMonster(Uid);
	if (!Picked) return;
	Picked->bSpecialSummoned = true;
	const bool bAttack = !AiHasFlipEffect(*Picked) && PreferredSummonPosition(*Picked, Side) == EDuelPosition::Attack;
	RequestOption(Side, *Picked, FString::Printf(TEXT("Cyber Jar: Special Summon %s in which position?"), *CardName(*Picked)),
		{ TEXT("Face-up Attack Position"), TEXT("Face-down Defense Position") }, bAttack ? 0 : 1, [this, Side, Uid](int32 Index)
		{
			FDuelCard* Placed = FindMonster(Uid);
			if (!Placed || bWinnerSet) return;
			if (Index != 0)
			{
				Log(FString::Printf(TEXT("%s a monster face-down with Cyber Jar."), *SideDoes(Side, TEXT("Special Summon"))), TEXT("effect"));
				return;
			}
			Placed->bFaceUp = true;
			Placed->SetTurn = -1;
			Placed->Position = EDuelPosition::Attack;
			if (EffectRuntime) EffectRuntime->RecomputeContinuous();
			Log(FString::Printf(TEXT("%s %s with Cyber Jar."), *SideDoes(Side, TEXT("Special Summon")), *CardName(*Placed)), TEXT("effect"));
			OnSummon(*Placed, true);
		});
}

bool FDuelEngine::DestroyMonster(FDuelCard& Card, bool bByBattle, FDuelCard* Attacker, bool bWasFaceDown, const FString& Reason)
{
	if (bWinnerSet)
	{
		return false;
	}
	FDuelCard* Existing = FindMonster(Card.Uid);
	if (!Existing)
	{
		return false;
	}
	const int32 Uid = Card.Uid;
	FDuelCard Dead = *Existing;
	if (EffectRuntime && EffectRuntime->ShouldPreventDestruction(Dead, bByBattle, Reason))
	{
		Log(FString::Printf(TEXT("%s is not destroyed (%s)."), *CardName(Dead), *Reason), TEXT("effect"));
		EmitVisual(EDuelVisualEventType::Effect, Dead.Controller, &Dead, 0, TEXT("DESTRUCTION PREVENTED"));
		if (bByBattle)
		{
			EffectRuntime->ConsumeBattleProtection(Uid);
		}
		return false;
	}
	if (bByBattle)
	{
		// A monster worn as an Equip Card is destroyed in its bearer's place.
		int32 ShieldUid = 0;
		for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Equip : SideRef(Side).Spells)
			{
				if (Equip.IsValid() && Equip.IsMonster() && Equip.EquippedToUid == Uid && Equip.Controller == Dead.Controller) ShieldUid = Equip.Uid;
			}
		}
		if (FDuelCard* Shield = ShieldUid != 0 ? FindSpellTrap(ShieldUid) : nullptr)
		{
			Log(FString::Printf(TEXT("%s is destroyed instead of %s."), *CardName(*Shield), *CardName(Dead)), TEXT("effect"));
			DestroySpellTrap(*Shield, true);
			return false;
		}
	}
	const int32 AttackerUid = Attacker ? Attacker->Uid : 0;
	const bool bBanishInstead = EffectRuntime && EffectRuntime->ShouldBanishInsteadOfGrave(Dead);
	const bool bWasFaceUp = Dead.bFaceUp && !bWasFaceDown;
	const EDuelOwner Controller = Dead.Controller;
	const int32 Zone = FindMonsterZone(Controller, Uid);
	if (bByBattle)
	{
		if (Dead.Owner == EDuelOwner::Opponent)
		{
			++ResultStats.MonstersDestroyedByBattle;
		}
		else if (Dead.Owner == EDuelOwner::Player)
		{
			++ResultStats.MonstersLostByBattle;
		}
	}

	if (!RemoveFromZone(Dead, Uid))
	{
		return false;
	}
	if (bByBattle) Dead.BattleDestroyedTurn = TurnNumber;
	if (DestroyGroupDepth > 0) DestroyGroupVictims.Add({ Controller, Dead.Data.Name });
	CleanupEquips(Dead);
	if (bWinnerSet)
	{
		// An equip-destruction trigger ended the duel before the monster's own
		// destruction resolved.  Place the already-removed card in its
		// destination, but do not run further destruction triggers.
		if (bBanishInstead)
		{
			MoveToBanished(Dead);
		}
		else
		{
			MoveToGraveRaw(Dead);
		}
		return true;
	}
	if (bBanishInstead)
	{
		MoveToBanished(Dead);
	}
	else
	{
		// Destruction owns the notification (OnDestroyed fires on_destroy,
		// on_battle_destroy and the single Graveyard event).
		MoveToGraveRaw(Dead);
	}
	Log(FString::Printf(TEXT("%s is destroyed%s."), *CardName(Dead),
		Reason.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" (%s)"), *Reason)), TEXT("destroy"));
	FDuelVisualEvent& DestroyEvent = EmitVisual(EDuelVisualEventType::Destroy, Controller, &Dead, 0, Reason);
	DestroyEvent.Zone = Zone;
	if (Dead.TokenDamage > 0)
	{
		InflictDamage(Controller, Dead.TokenDamage, CardName(Dead));
		if (bWinnerSet)
		{
			return true;
		}
	}
	if (bByBattle && Dead.TokenBattleDamage > 0)
	{
		InflictDamage(Other(Controller), Dead.TokenBattleDamage, CardName(Dead));
		if (bWinnerSet)
		{
			return true;
		}
	}
	const bool bEffectsNegated = bByBattle && EffectRuntime && EffectRuntime->NegatesBattleVictims(AttackerUid);
	if (bEffectsNegated)
	{
		Log(FString::Printf(TEXT("The effects of %s are negated."), *CardName(Dead)), TEXT("effect"));
		EffectRuntime->NegateEffectsInGraveyard(Uid);
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnDestroyed(Dead, bByBattle, Reason, !bBanishInstead);
		if (bWinnerSet)
		{
			// The destruction trigger ended the duel.  The card is already in
			// the Graveyard/Banished pile; no further triggers may mutate the
			// board or Life Points after the result is final.
			return true;
		}
		if (bByBattle && AttackerUid != 0)
		{
			if (FDuelCard* SurvivingAttacker = FindMonster(AttackerUid))
			{
				EffectRuntime->OnBattleDestroyByAttacker(*SurvivingAttacker, Dead);
				if (bWinnerSet)
				{
					return true;
				}
			}
		}
	}

	if (bBanishInstead || Dead.bToken)
	{
		// Everything below asks for a monster that was sent to the Graveyard.
		CheckWinner();
		return true;
	}

	// Its own effect starts in the Graveyard and belongs to its owner, not to whoever borrowed it.
	Dead.Controller = Dead.Owner;
	const EDuelOwner Heir = Dead.Owner;

	// Battle-triggered floaters.
	if (bByBattle && !bEffectsNegated)
	{
		if (IsName(Dead, TEXT("UFO Turtle")))
		{
			SpecialSummonAttributeFromDeck(Dead, TEXT("FIRE"), 1500);
		}
		else if (IsName(Dead, TEXT("Mother Grizzly")))
		{
			SpecialSummonAttributeFromDeck(Dead, TEXT("WATER"), 1500);
		}
		else if (IsName(Dead, TEXT("Flying Kamakiri #1")))
		{
			SpecialSummonAttributeFromDeck(Dead, TEXT("WIND"), 1500);
		}
		else if (IsName(Dead, TEXT("Birdface")))
		{
			TArray<int32> Harpies;
			for (const TCHAR* Name : { TEXT("Harpie Lady"), TEXT("Cyber Harpie Lady") })
			{
				// Copies of one card are the same choice.
				if (const FDuelCard* Harpie = FindCardInDeck(Heir, Name)) Harpies.Add(Harpie->Uid);
			}
			ChooseCardsFor(Heir, Dead, TEXT("Choose a Harpie Lady to add to your hand with Birdface."), Harpies, 1, Harpies,
				[this, Heir](const TArray<int32>& Picked)
				{
					FDuelCard Harpie;
					if (Picked.Num() == 0 || !RemoveFromZone(Harpie, Picked[0])) return;
					EmitVisual(EDuelVisualEventType::Search, Heir, &Harpie, 0, TEXT("BIRDFACE"));
					SideRef(Heir).Hand.Add(Harpie);
					Log(FString::Printf(TEXT("Birdface adds %s to the hand."), *CardName(Harpie)), TEXT("effect"));
					ShuffleSide(SideRef(Heir));
				}, true);
		}
		else if (Controller == Heir && IsName(Dead, TEXT("T.A.D.P.O.L.E.")))
		{
			AddFromDeckToHand(Heir, TEXT("T.A.D.P.O.L.E."), 3);
			ShuffleSide(SideRef(Heir));
		}
		else if (IsName(Dead, TEXT("Silpheed")))
		{
			FDuelSide& Victim = SideRef(Other(Heir));
			if (Victim.Hand.Num() > 0)
			{
				const int32 Index = Random.RandRange(0, Victim.Hand.Num() - 1);
				FDuelCard Discarded = Victim.Hand[Index];
				Victim.Hand.RemoveAt(Index);
				EmitVisual(EDuelVisualEventType::Discard, Other(Heir), &Discarded, 0, TEXT("SILPHEED"));
				MoveToGrave(Discarded, TEXT("discard"), false);
				Log(FString::Printf(TEXT("Silpheed makes %s discard a card at random."), *Victim.Name), TEXT("effect"));
			}
		}

	}
	if (bByBattle) OfferHeroSignal(Controller);

	if (bWinnerSet)
	{
		return true;
	}

	if (!bEffectsNegated) ResolveFallenMonster(Dead, bWasFaceUp);
	if (bWinnerSet)
	{
		return true;
	}

	// Backfire burns the opponent when a FIRE monster on its controller's side dies.
	if (Dead.HasAttribute(TEXT("FIRE")))
	{
		for (const FDuelCard& Spell : SideRef(Controller).Spells)
		{
			if (Spell.IsValid() && Spell.bFaceUp && IsName(Spell, TEXT("Backfire")) && !(EffectRuntime && EffectRuntime->IsTrapEffectNegated()))
			{
				InflictDamage(Other(Controller), 500, TEXT("Backfire"));
				break;
			}
		}
	}

	CheckWinner();
	return true;
}

void FDuelEngine::DrawForPoisonDrawFrog(const FDuelCard& Frog)
{
	if (bWinnerSet || !IsName(Frog, TEXT("Poison Draw Frog")) || SideRef(Frog.Owner).Deck.Num() == 0) return;
	Log(TEXT("Poison Draw Frog draws a card."), TEXT("effect"));
	Draw(Frog.Owner, 1);
}

void FDuelEngine::ResolveFallenMonster(const FDuelCard& Dead, bool bWasFaceUp)
{
	const EDuelOwner Controller = Dead.Controller;
	if (IsName(Dead, TEXT("Winged Kuriboh")))
	{
		SideRef(Controller).bBattleDamageZeroThisTurn = true;
		Log(TEXT("Winged Kuriboh reduces this turn's battle damage to 0."), TEXT("effect"));
	}
	if (IsName(Dead, TEXT("Kaiser Glider")))
	{
		TArray<int32> Uids;
		for (EDuelOwner FieldSide : { Other(Controller), Controller })
		{
			for (const FDuelCard& Monster : SideRef(FieldSide).Monsters) if (Monster.IsValid()) Uids.Add(Monster.Uid);
		}
		const FDuelCard* Best = ChooseMonster(Other(Controller), [](const FDuelCard&) { return true; }, true);
		ChooseCardsFor(Controller, Dead, TEXT("Choose a monster to return to the hand with Kaiser Glider."), Uids, 1, { Best ? Best->Uid : 0 },
			[this](const TArray<int32>& Picked)
			{
				FDuelCard Copy;
				if (Picked.Num() == 0 || !FindMonster(Picked[0]) || !RemoveFromZone(Copy, Picked[0])) return;
				CleanupEquips(Copy);
				Log(FString::Printf(TEXT("Kaiser Glider returns %s to the hand."), *PublicCardName(Copy)), TEXT("effect"));
				MoveToHand(Copy);
			});
	}
	if (bWasFaceUp)
	{
		DrawForPoisonDrawFrog(Dead);
		if (bWinnerSet) return;
	}
	if (IsName(Dead, TEXT("Granadora")))
	{
		InflictDamage(Controller, 2000, TEXT("Granadora"));
	}
	if (IsName(Dead, TEXT("The Thing in the Crater")) && EmptyMonsterZone(Controller) != INDEX_NONE)
	{
		TArray<int32> Uids;
		int32 Best = 0;
		for (const FDuelCard& HandCard : SideRef(Controller).Hand)
		{
			if (!HandCard.IsMonster() || HandCard.Data.MonsterType != TEXT("Pyro") || !CanBeSpecialSummonedByEffect(HandCard)) continue;
			Uids.Add(HandCard.Uid);
			const FDuelCard* Current = FindCard(Best);
			if (!Current || HandCard.Data.Atk > Current->Data.Atk) Best = HandCard.Uid;
		}
		ChooseCardsFor(Controller, Dead, TEXT("Choose a Pyro monster to Special Summon with The Thing in the Crater."), Uids, 1, { Best },
			[this, Controller](const TArray<int32>& Picked)
			{
				if (Picked.Num() > 0) SummonFromHandOrDeck(Controller, Picked[0], TEXT("effect"));
			}, true);
	}
}

void FDuelEngine::OfferHeroSignal(EDuelOwner Side)
{
	if (EmptyMonsterZone(Side) == INDEX_NONE) return;
	const FDuelCard* Signal = SideRef(Side).Spells.FindByPredicate([this](const FDuelCard& Trap)
	{
		return Trap.IsValid() && !Trap.bFaceUp && IsName(Trap, TEXT("Hero Signal")) && !IsSetTooRecently(Trap)
			&& !(EffectRuntime && EffectRuntime->IsCardActivationLocked(Trap));
	});
	TArray<int32> Heroes = ElementalHeroUids(Side);
	if (!Signal || Heroes.Num() == 0) return;
	const int32 SignalUid = Signal->Uid;
	ChooseCardsFor(Side, *Signal, TEXT("Activate Hero Signal? Choose the Elemental Hero to Special Summon."), Heroes, 1, { Heroes[0] },
		[this, Side, SignalUid](const TArray<int32>& Picked)
		{
			if (Picked.Num() > 0) ActivateHeroSignal(Side, SignalUid, Picked[0]);
		}, true);
}

void FDuelEngine::ActivateHeroSignal(EDuelOwner Side, int32 SignalUid, int32 HeroUid)
{
	FDuelCard* Signal = FindSpellTrap(SignalUid);
	if (bWinnerSet || !Signal) return;
	Signal->bFaceUp = true;
	Log(FString::Printf(TEXT("%s Hero Signal!"), *SideDoes(Side, TEXT("activate"))), TEXT("trap"));
	FDuelVisualEvent& SignalEvent = EmitVisual(EDuelVisualEventType::Trap, Side, Signal, 0, TEXT("Hero Signal"));
	SignalEvent.Zone = FindSpellZone(Side, SignalUid);
	SummonFromHandOrDeck(Side, HeroUid, TEXT("trap"));
	if (FindSpellTrap(SignalUid)) SendResolvedTrap(SignalUid);
}

void FDuelEngine::SendResolvedTrap(int32 Uid)
{
	// A Trap that has done its work goes to the Graveyard; nothing destroyed it.
	FDuelCard Copy;
	if (FindSpellTrap(Uid) && RemoveFromZone(Copy, Uid))
	{
		Copy.bFaceUp = true;
		MoveToGrave(Copy, TEXT("resolve"), true);
	}
}

void FDuelEngine::DestroySpellTrap(FDuelCard& Card, bool bByEffect)
{
	if (!Card.IsValid())
	{
		return;
	}
	FDuelCard* Existing = FindSpellTrap(Card.Uid);
	if (!Existing)
	{
		return;
	}
	const FString Name = Existing->Data.Name;
	const int32 Uid = Existing->Uid;
	const EDuelOwner Controller = Existing->Controller;
	const int32 Zone = FindSpellZone(Controller, Uid);
	const int32 TargetUid = Existing->EquippedToUid != 0 ? Existing->EquippedToUid : Existing->TiedToUid;

	const bool bWasFaceUp = Existing->bFaceUp;
	const int32 BearerUid = Existing->EquippedToUid;

	FDuelCard Copy;
	if (!RemoveFromZone(Copy, Uid))
	{
		return;
	}
	Copy.Controller = Copy.Owner;
	Copy.bFaceUp = true;
	Copy.Position = EDuelPosition::Attack;
	Copy.EquippedToUid = 0;
	Copy.TiedToUid = 0;

	if (Name == TEXT("Snatch Steal") && TargetUid != 0)
	{
		if (FDuelCard* Target = FindMonster(TargetUid))
		{
			ReturnControl(*Target);
		}
	}
	else if (Name == TEXT("Big Bang Shot") && TargetUid != 0)
	{
		FDuelCard Bearer;
		if (FindMonster(TargetUid) && RemoveFromZone(Bearer, TargetUid))
		{
			CleanupEquips(Bearer);
			Log(FString::Printf(TEXT("%s is removed from play with Big Bang Shot."), *CardName(Bearer)), TEXT("effect"));
			MoveToBanished(Bearer);
		}
	}
	else if ((Name == TEXT("Premature Burial") || Name == TEXT("Call of the Haunted") || Name == TEXT("Autonomous Action Unit")
		|| Name == TEXT("Ninjitsu Art of Transformation"))
		&& TargetUid != 0)
	{
		if (FDuelCard* Target = FindMonster(TargetUid))
		{
			DestroyMonster(*Target, false, nullptr, false, Name);
		}
	}
	if (bWinnerSet)
	{
		// The attached-monster destruction ended the duel.  The Spell/Trap is
		// already removed from the field, so place it silently and stop.
		MoveToGraveRaw(Copy);
		return;
	}

	MoveToGraveRaw(Copy);
	Log(FString::Printf(TEXT("%s is destroyed."), *Name), TEXT("destroy"));
	FDuelVisualEvent& DestroyEvent = EmitVisual(EDuelVisualEventType::Destroy, Controller, &Copy, 0, Name);
	DestroyEvent.Zone = Zone;
	if (EffectRuntime)
	{
		// Effects see the card as it last was on the field.
		FDuelCard LastSeen = Copy;
		LastSeen.bFaceUp = bWasFaceUp;
		LastSeen.EquippedToUid = BearerUid;
		EffectRuntime->OnDestroyed(LastSeen, false, Name, true);
	}
	if (Name == TEXT("Black Pendant"))
	{
		InflictDamage(Other(Controller), 500, TEXT("Black Pendant"));
	}
}

void FDuelEngine::EndDestroyGroup()
{
	if (--DestroyGroupDepth > 0) return;
	const TArray<TPair<EDuelOwner, FString>> Victims = DestroyGroupVictims;
	DestroyGroupVictims.Reset();
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		auto Fell = [&Victims, Side](const TCHAR* Name)
		{
			return Victims.ContainsByPredicate([Side, Name](const TPair<EDuelOwner, FString>& Victim)
			{
				return Victim.Key == Side && Victim.Value == Name;
			});
		};
		if (!bWinnerSet && Fell(TEXT("Andro Sphinx")) && Fell(TEXT("Sphinx Teleia"))) OfferTheinen(Side);
	}
}

void FDuelEngine::OfferTheinen(EDuelOwner Side)
{
	const TCHAR* Name = TEXT("Theinen the Great Sphinx");
	constexpr int32 Cost = 500;
	const FDuelCard* Theinen = FindMonsterInHand(Side, Name);
	if (!Theinen) Theinen = FindCardInDeck(Side, Name);
	if (!Theinen || SideRef(Side).LP <= Cost || EmptyMonsterZone(Side) == INDEX_NONE || !CanBeSpecialSummonedByEffect(*Theinen)) return;
	const int32 Uid = Theinen->Uid;
	auto Summon = [this, Side, Uid, Cost](bool bAccept)
	{
		if (!bAccept || bWinnerSet || EmptyMonsterZone(Side) == INDEX_NONE) return;
		PayLp(Side, Cost, TEXT("Theinen the Great Sphinx"));
		FDuelCard Copy;
		if (bWinnerSet || !RemoveFromZone(Copy, Uid)) return;
		const bool bFromDeck = Copy.LastZone == EDuelZone::Deck;
		if (!PlaceMonster(Side, Copy, true, EDuelPosition::Attack)) return;
		if (bFromDeck) ShuffleSide(SideRef(Side));
		Log(FString::Printf(TEXT("Both Sphinxes have fallen: %s Theinen the Great Sphinx."), *SideDoes(Side, TEXT("Special Summon"))), TEXT("summon"));
		ChooseSummonPosition(Side, Uid, [this](FDuelCard& Placed) { OnSummon(Placed, true); });
	};
	if (Side == EDuelOwner::Player && UsesPlayerResponseWindows())
	{
		RequestOptionalTrigger(*Theinen, TEXT("Pay 500 Life Points to Special Summon Theinen the Great Sphinx?"), true, Summon);
	}
	else Summon(true);
}

void FDuelEngine::CleanupEquips(FDuelCard& Card)
{
	TArray<int32> EquipUids;
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Spell : SideRef(Side).Spells)
		{
			// The art stays behind when the transformed monster is gone.
			const bool bStays = IsName(Spell, TEXT("Ninjitsu Art of Transformation"));
			if (Spell.IsValid() && !bStays && (Spell.EquippedToUid == Card.Uid || Spell.TiedToUid == Card.Uid))
			{
				EquipUids.Add(Spell.Uid);
			}
		}
	}
	for (int32 Uid : EquipUids)
	{
		if (bWinnerSet)
		{
			break;
		}
		if (FDuelCard* Spell = FindSpellTrap(Uid))
		{
			DestroySpellTrap(*Spell, true);
		}
	}
}

void FDuelEngine::DestroyAllMonsters(const FString& Reason)
{
	TArray<int32> Uids;
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Monster : SideRef(Side).Monsters)
		{
			if (Monster.IsValid()) Uids.Add(Monster.Uid);
		}
	}
	BeginDestroyGroup();
	for (int32 Uid : Uids)
	{
		if (bWinnerSet)
		{
			break;
		}
		if (FDuelCard* Monster = FindMonster(Uid))
		{
			DestroyMonster(*Monster, false, nullptr, false, Reason);
		}
	}
	EndDestroyGroup();
}

void FDuelEngine::DestroyAllSpellTraps(bool bByEffect)
{
	TArray<int32> Uids;
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Spell : SideRef(Side).Spells)
		{
			if (Spell.IsValid()) Uids.Add(Spell.Uid);
		}
		if (SideRef(Side).Field.IsValid()) Uids.Add(SideRef(Side).Field.Uid);
	}
	for (int32 Uid : Uids)
	{
		if (bWinnerSet)
		{
			break;
		}
		if (FDuelCard* Spell = FindSpellTrap(Uid))
		{
			DestroySpellTrap(*Spell, bByEffect);
		}
	}
}

void FDuelEngine::ReturnSpellTrapToHand(FDuelCard& Spell)
{
	if (!Spell.IsValid())
	{
		return;
	}
	FDuelCard* Existing = FindSpellTrap(Spell.Uid);
	if (!Existing)
	{
		return;
	}
	const FString Name = Existing->Data.Name;
	const int32 TargetUid = Existing->EquippedToUid != 0 ? Existing->EquippedToUid : Existing->TiedToUid;
	FDuelCard Copy;
	if (!RemoveFromZone(Copy, Existing->Uid))
	{
		return;
	}
	if (Name == TEXT("Snatch Steal") && TargetUid != 0)
	{
		if (FDuelCard* Target = FindMonster(TargetUid)) ReturnControl(*Target);
	}
	else if (Name == TEXT("Big Bang Shot") && TargetUid != 0)
	{
		FDuelCard Bearer;
		if (FindMonster(TargetUid) && RemoveFromZone(Bearer, TargetUid))
		{
			CleanupEquips(Bearer);
			Log(FString::Printf(TEXT("%s is removed from play with Big Bang Shot."), *CardName(Bearer)), TEXT("effect"));
			MoveToBanished(Bearer);
		}
	}
	else if ((Name == TEXT("Premature Burial") || Name == TEXT("Call of the Haunted") || Name == TEXT("Autonomous Action Unit")
		|| Name == TEXT("Ninjitsu Art of Transformation"))
		&& TargetUid != 0)
	{
		if (FDuelCard* Target = FindMonster(TargetUid))
		{
			DestroyMonster(*Target, false, nullptr, false, Name);
		}
	}
	MoveToHand(Copy);
}

void FDuelEngine::ReturnAllSpellTrapsToHand(int32 KeepUid)
{
	TArray<int32> Uids;
	for (EDuelOwner Side : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Spell : SideRef(Side).Spells)
		{
			if (Spell.IsValid() && Spell.Uid != KeepUid) Uids.Add(Spell.Uid);
		}
		if (SideRef(Side).Field.IsValid()) Uids.Add(SideRef(Side).Field.Uid);
	}
	for (int32 Uid : Uids)
	{
		if (FDuelCard* Spell = FindSpellTrap(Uid))
		{
			ReturnSpellTrapToHand(*Spell);
		}
	}
}

void FDuelEngine::AttachEquip(FDuelCard& Equip, FDuelCard& Target)
{
	Equip.EquippedToUid = Target.Uid;
	if (EffectRuntime)
	{
		EffectRuntime->RecomputeContinuous();
		EffectRuntime->OnEquipped(Equip, Target);
	}
}

void FDuelEngine::ReturnControl(FDuelCard& Card)
{
	if (Card.Controller == Card.Owner)
	{
		return;
	}
	const FDuelCard Before = Card;
	FDuelCard Copy;
	if (!RemoveFromZone(Copy, Before.Uid))
	{
		return;
	}
	if (EmptyMonsterZone(Copy.Owner) != INDEX_NONE) KeepAlteredData(Copy, Before);
	Copy.Controller = Copy.Owner;
	if (PlaceMonster(Copy.Owner, Copy, Copy.bFaceUp, Copy.Position))
	{
		Log(FString::Printf(TEXT("%s returns to %s's control."), *CardName(Copy), *SideRef(Copy.Owner).Name), TEXT("effect"));
	}
	else
	{
		MoveToGrave(Copy, TEXT("no monster zone"), true);
	}
}

bool FDuelEngine::TakeControl(int32 Uid, EDuelOwner Side)
{
	const FDuelCard* Card = FindMonster(Uid);
	if (!Card || Card->Controller == Side || EmptyMonsterZone(Side) == INDEX_NONE
		|| (EffectRuntime && EffectRuntime->IsControlLocked(Uid)))
	{
		return false;
	}
	const FDuelCard Before = *Card;
	FDuelCard Copy;
	if (!RemoveFromZone(Copy, Uid))
	{
		return false;
	}
	KeepAlteredData(Copy, Before);
	if (!PlaceMonster(Side, Copy, Copy.bFaceUp, Copy.Position))
	{
		return false;
	}
	if (FDuelCard* Placed = FindMonster(Uid))
	{
		// It is the same monster: what it did this turn still counts.
		Placed->SummonedTurn = Copy.SummonedTurn;
		Placed->SetTurn = Copy.SetTurn;
		Placed->bHasAttacked = Copy.bHasAttacked;
		Placed->AttacksUsed = Copy.AttacksUsed;
		EmitVisual(EDuelVisualEventType::Effect, Side, Placed, 0, TEXT("CONTROL"));
	}
	Log(FString::Printf(TEXT("%s control of %s."), *SideDoes(Side, TEXT("take")),
		Copy.bFaceUp ? *CardName(Copy) : TEXT("a face-down monster")), TEXT("effect"));
	return true;
}

EDuelPosition FDuelEngine::PreferredSummonPosition(const FDuelCard& Card, EDuelOwner Side) const
{
	const int32 Atk = Card.Data.Atk;
	const int32 Threat = AiBestAtk(Other(Side), false);
	const bool bCanStillAttack = Side == ActiveSide && IsBattlePhaseAllowed()
		&& (Phase == EDuelPhase::Main1 || Phase == EDuelPhase::Battle) && CountMonsters(Other(Side)) == 0;
	return Atk > 0 && (Atk >= Threat || bCanStillAttack) ? EDuelPosition::Attack : EDuelPosition::Defense;
}

void FDuelEngine::SkipBattlePhases(EDuelOwner Side, int32 Count)
{
	SideRef(Side).SkipBattles += Count;
	Log(FString::Printf(TEXT("%s must skip the Battle Phase."), *SideRef(Side).Name), TEXT("effect"));
}

void FDuelEngine::CloseTurn(EDuelOwner Side)
{
	FDuelSide& State = SideRef(Side);
	// Only a turn that could have had a Battle Phase counts as skipping one.
	if (State.SkipBattles > 0 && !bBattlePhaseThisTurn && (bScenarioActive || TurnNumber > 1))
	{
		--State.SkipBattles;
	}
	for (EDuelOwner Seat : { Side, Other(Side) })
	{
		if (bWinnerSet || SideRef(Seat).WinCountdown <= 0) continue;
		if (--SideRef(Seat).WinCountdown == 0)
		{
			EndDuel(Seat, TEXT("Final Countdown reached zero."));
		}
		else
		{
			Log(FString::Printf(TEXT("Final Countdown: %d turns left."), SideRef(Seat).WinCountdown), TEXT("effect"));
		}
	}
}

int32 FDuelEngine::InflictDamage(EDuelOwner Side, int32 Amount, const FString& Reason, bool bCheckWinner)
{
	LastDamageReason = Reason;
	if (Amount <= 0 || bWinnerSet)
	{
		return 0;
	}
	if (!bApplyingBattleDamage && EffectRuntime && EffectRuntime->ShouldPreventEffectDamage(Side))
	{
		Log(FString::Printf(TEXT("%s's effect damage becomes 0."), *SideRef(Side).Name), TEXT("effect"));
		return 0;
	}
	FDuelSide& State = SideRef(Side);
	// Statistics use the Life Points actually removed.  Overkill still shows
	// the requested amount in the log/visual event, but it must not satisfy a
	// damage objective that the duelist did not really take.
	const int32 ActualLoss = FMath::Min(State.LP, Amount);
	if (!bApplyingBattleDamage && Side == EDuelOwner::Opponent)
	{
		ResultStats.EffectDamageDealt += ActualLoss;
	}
	// Life Points are a count, not a signed total: overkill damage clamps at 0
	// so every consumer (HUD, result stats, save) observes a legal value.
	State.LP = FMath::Max(0, State.LP - Amount);
	Log(FString::Printf(TEXT("%s %s %d damage%s."), *State.Name,
		State.Owner == EDuelOwner::Player ? TEXT("take") : TEXT("takes"), Amount,
		Reason.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" (%s)"), *Reason)), TEXT("damage"));
	EmitVisual(EDuelVisualEventType::Damage, Side, nullptr, Amount, Reason);
	if (bCheckWinner)
	{
		CheckWinner();
		NotifyDamageTaken(Side, ActualLoss, bApplyingBattleDamage);
	}
	return ActualLoss;
}

void FDuelEngine::InflictDamageToBoth(int32 Amount, const FString& Reason)
{
	const EDuelOwner First = ActiveSide;
	const int32 FirstLoss = InflictDamage(First, Amount, Reason, false);
	const int32 SecondLoss = InflictDamage(Other(First), Amount, Reason, false);
	CheckWinner();
	NotifyDamageTaken(First, FirstLoss, false);
	NotifyDamageTaken(Other(First), SecondLoss, false);
}

void FDuelEngine::NotifyDamageTaken(EDuelOwner Side, int32 Amount, bool bByBattle)
{
	if (Amount > 0 && !bWinnerSet && EffectRuntime)
	{
		const bool bWasBattle = bApplyingBattleDamage;
		bApplyingBattleDamage = false;
		EffectRuntime->OnDamageTaken(Side, Amount, bByBattle);
		bApplyingBattleDamage = bWasBattle;
	}
}

void FDuelEngine::InflictBattleDamage(EDuelOwner Side, int32 Amount, const FString& Reason)
{
	if (Amount <= 0 || bWinnerSet)
	{
		return;
	}
	if (EffectRuntime && EffectRuntime->ShouldPreventBattleDamage(Side))
	{
		Log(FString::Printf(TEXT("%s's battle damage is prevented."), *SideRef(Side).Name), TEXT("effect"));
		return;
	}
	if (SideRef(Side).bBattleDamageZeroThisTurn)
	{
		Log(FString::Printf(TEXT("%s's battle damage becomes 0."), *SideRef(Side).Name), TEXT("effect"));
		return;
	}
	if (!SideRef(Side).bAttackDamageZero && Side != ActiveSide && (Side != EDuelOwner::Player || !UsesPlayerResponseWindows())
		&& (Amount >= SideRef(Side).LP || Amount >= 2000))
	{
		// A side without response windows uses Kuriboh when it really hurts.
		DiscardKuriboh(Side);
	}
	if (SideRef(Side).bAttackDamageZero)
	{
		Log(FString::Printf(TEXT("%s's battle damage becomes 0."), *SideRef(Side).Name), TEXT("effect"));
		return;
	}
	SideRef(Side).BattleDamageTaken += Amount;
	const int32 ActualLoss = FMath::Min(SideRef(Side).LP, Amount);
	if (Side == EDuelOwner::Opponent)
	{
		ResultStats.BattleDamageDealt += ActualLoss;
	}
	else if (Side == EDuelOwner::Player)
	{
		ResultStats.BattleDamageTaken += ActualLoss;
	}
	bApplyingBattleDamage = true;
	InflictDamage(Side, Amount, Reason);
	bApplyingBattleDamage = false;
}

void FDuelEngine::GainLp(EDuelOwner Side, int32 Amount, const FString& Reason)
{
	if (Amount <= 0 || bWinnerSet) return;
	// D9: clamped so accumulated script-driven heals cannot overflow int32.
	SideRef(Side).LP = FMath::Min(SideRef(Side).LP + Amount, MaxLifePoints);
	Log(FString::Printf(TEXT("%s %d LP%s."), *SideDoes(Side, TEXT("gain")), Amount,
		Reason.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" (%s)"), *Reason)), TEXT("heal"));
	EmitVisual(EDuelVisualEventType::Heal, Side, nullptr, Amount, Reason);
	if (EffectRuntime)
	{
		EffectRuntime->OnLpGained(Side, Amount);
	}
}

void FDuelEngine::PayLp(EDuelOwner Side, int32 Amount, const FString& Reason)
{
	if (Amount <= 0 || bWinnerSet) return;
	SideRef(Side).LP = FMath::Max(0, SideRef(Side).LP - Amount);
	Log(FString::Printf(TEXT("%s %d LP%s."), *SideDoes(Side, TEXT("pay")), Amount,
		Reason.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" (%s)"), *Reason)), TEXT("lp"));
	EmitVisual(EDuelVisualEventType::Cost, Side, nullptr, Amount, Reason.IsEmpty() ? TEXT("COST") : Reason);
	CheckWinner();
}

bool FDuelEngine::IsContinuousTrap(const FString& Name) const
{
	return IsContinuousTrapName(Name);
}

bool FDuelEngine::IsFieldSpellCard(const FDuelCard& Card) const
{
	return Card.Data.Subtype == TEXT("Field") || IsFieldSpellName(Card.Data.Name);
}

bool FDuelEngine::IsPersistentSpellTrap(const FDuelCard& Card) const
{
	if (!Card.IsSpell() && !Card.IsTrap())
	{
		return false;
	}
	if (EffectRuntime && EffectRuntime->ShouldStayOnFieldAfterActivation(Card))
	{
		return true;
	}
	const FString& Subtype = Card.Data.Subtype;
	return Subtype == TEXT("Equip")
		|| Subtype == TEXT("Field")
		|| Subtype == TEXT("Continuous")
		|| IsFieldSpellName(Card.Data.Name)
		|| IsEquipName(Card.Data.Name)
		|| IsContinuousTrapName(Card.Data.Name);
}

bool FDuelEngine::IsManualTrapCard(const FDuelCard& Card) const
{
	if (!Card.IsTrap())
	{
		return false;
	}
	if (IsManualTrapName(Card.Data.Name))
	{
		return true;
	}
	if (EffectRuntime)
	{
		if (Card.Data.Subtype == TEXT("Continuous")
			&& EffectRuntime->HasScriptTrigger(Card.Data.Id, EDEffectTrigger::OnActivate))
		{
			return true;
		}
		if (EffectRuntime->HasScriptTrigger(Card.Data.Id, EDEffectTrigger::Manual)
			|| EffectRuntime->HasScriptTrigger(Card.Data.Id, EDEffectTrigger::Continuous))
		{
			return true;
		}
		// A Trap whose script runs on activation (Compulsory Evacuation
		// Device, Raigeki Break, Jar of Greed, ...) is activated by its
		// controller whenever its timing allows.  Event Traps (Sakuretsu
		// Armor, Bottomless Trap Hole) and the legacy automatic Traps keep
		// their own trigger windows.
		const FString& Name = Card.Data.Name;
		const bool bLegacyAutomatic = IsLegacyAttackTrapName(Name)
			|| Name == TEXT("Trap Hole") || Name == TEXT("Torrential Tribute")
			|| Name == TEXT("Magic Jammer") || Name == TEXT("Seven Tools of the Bandit");
		return !bLegacyAutomatic
			&& EffectRuntime->HasScriptTrigger(Card.Data.Id, EDEffectTrigger::OnActivate)
			&& !EffectRuntime->HasEventTrapTrigger(Card.Data.Id);
	}
	return false;
}

// ---------------------------------------------------------------------------
// Summon helpers used by card effects
// ---------------------------------------------------------------------------

void FDuelEngine::SortByName(TArray<int32>& Uids) const
{
	Uids.Sort([this](int32 A, int32 B)
	{
		const FDuelCard* CA = FindCard(A);
		const FDuelCard* CB = FindCard(B);
		return CA && CB && CA->Data.Name != CB->Data.Name ? CA->Data.Name < CB->Data.Name : A < B;
	});
}

bool FDuelEngine::SummonFromHandOrDeck(EDuelOwner Side, int32 Uid, const TCHAR* InLogType, bool bAnyPosition)
{
	FDuelSide& State = SideRef(Side);
	const bool bFromDeck = State.Deck.ContainsByPredicate([Uid](const FDuelCard& C) { return C.Uid == Uid; });
	FDuelCard Copy;
	if (EmptyMonsterZone(Side) == INDEX_NONE || !RemoveFromZone(Copy, Uid)) return false;
	const bool bPlaced = PlaceMonster(Side, Copy, true, EDuelPosition::Attack);
	if (!bPlaced) MoveToGrave(Copy, TEXT("no monster zone"), false);
	if (bFromDeck) ShuffleSide(State);
	FDuelCard* Placed = bPlaced ? FindMonster(Uid) : nullptr;
	if (!Placed) return false;
	Placed->bSpecialSummoned = true;
	Log(FString::Printf(TEXT("%s %s from the %s."), *SideDoes(Side, TEXT("Special Summon")), *CardName(*Placed),
		bFromDeck ? TEXT("Deck") : TEXT("hand")), InLogType);
	if (bAnyPosition) ChooseSummonPosition(Side, Uid, [this](FDuelCard& Summoned) { OnSummon(Summoned, true); });
	else OnSummon(*Placed, true);
	return true;
}

void FDuelEngine::SpecialSummonAttributeFromDeck(const FDuelCard& Source, const FString& Attribute, int32 MaxAtk)
{
	const EDuelOwner Side = Source.Controller;
	if (EmptyMonsterZone(Side) == INDEX_NONE) return;
	TArray<int32> Uids;
	const FDuelCard* Best = nullptr;
	for (const FDuelCard& Card : SideRef(Side).Deck)
	{
		if (!Card.IsMonster() || !Card.HasAttribute(Attribute) || Card.Data.Atk > MaxAtk || !CanBeSpecialSummonedByEffect(Card)) continue;
		Uids.Add(Card.Uid);
		// The strongest legal target rather than the first one in deck order.
		if (!Best || Card.Data.Atk > Best->Data.Atk) Best = &Card;
	}
	if (!Best) return;
	const int32 BestUid = Best->Uid;
	SortByName(Uids);
	ChooseCardsFor(Side, Source, FString::Printf(TEXT("Choose a %s monster to Special Summon with %s."), *Attribute, *CardName(Source)), Uids, 1, { BestUid },
		[this, Side](const TArray<int32>& Picked)
		{
			if (Picked.Num() > 0) SummonFromHandOrDeck(Side, Picked[0], TEXT("effect"), false);
		}, true);
}

void FDuelEngine::AddFromDeckToHand(EDuelOwner Side, const FString& Name, int32 Limit)
{
	FDuelSide& State = SideRef(Side);
	for (int32 I = 0; I < Limit; ++I)
	{
		int32 FoundIndex = INDEX_NONE;
		for (int32 J = 0; J < State.Deck.Num(); ++J)
		{
			if (State.Deck[J].Data.Name == Name)
			{
				FoundIndex = J;
				break;
			}
		}
		if (FoundIndex == INDEX_NONE) return;
		FDuelCard Card = State.Deck[FoundIndex];
		State.Deck.RemoveAt(FoundIndex);
		EmitVisual(EDuelVisualEventType::Search, Side, &Card, 0, Name);
		State.Hand.Add(Card);
		Log(FString::Printf(TEXT("%s %s from the Deck to the hand."), *SideDoes(Side, TEXT("add")), *Name), TEXT("effect"));
	}
}

TArray<int32> FDuelEngine::ElementalHeroUids(EDuelOwner Side) const
{
	const FDuelSide& State = SideRef(Side);
	TArray<int32> Uids;
	for (const TArray<FDuelCard>* Zone : { &State.Deck, &State.Hand })
	{
		TArray<int32> Here;
		for (const FDuelCard& Card : *Zone)
		{
			if (Card.IsMonster() && IsElementalHero(Card) && !Card.IsFusion() && GetEffectiveLevel(Card) <= 4 && CanBeSpecialSummonedByEffect(Card)) Here.Add(Card.Uid);
		}
		SortByName(Here);
		Uids.Append(Here);
	}
	return Uids;
}

void FDuelEngine::SpecialSummonHarpieSisters(EDuelOwner Side, const FDuelCard& Source)
{
	if (EmptyMonsterZone(Side) == INDEX_NONE) return;
	const FDuelSide& State = SideRef(Side);
	TArray<int32> Uids;
	for (const TCHAR* Name : { TEXT("Harpie Lady Sisters"), TEXT("Harpie Lady"), TEXT("Cyber Harpie Lady") })
	{
		for (const TArray<FDuelCard>* Zone : { &State.Hand, &State.Deck })
		{
			// Copies of one card in one place are the same choice.
			if (const FDuelCard* Card = Zone->FindByPredicate([this, Name](const FDuelCard& C) { return IsName(C, Name); })) Uids.Add(Card->Uid);
		}
	}
	if (Uids.Num() == 0) return;
	ChooseCardsFor(Side, Source, TEXT("Choose the monster to Special Summon with Elegant Egotist."), Uids, 1, { Uids[0] },
		[this, Side](const TArray<int32>& Picked)
		{
			if (Picked.Num() > 0) SummonFromHandOrDeck(Side, Picked[0], TEXT("effect"));
		});
}

// ---------------------------------------------------------------------------
// Spell / Trap resolution
// ---------------------------------------------------------------------------

bool FDuelEngine::IsLegalEquipTarget(const FDuelCard& Card, EDuelOwner Side, const FString& Name) const
{
	// An Equip Spell can equip any face-up monster on the field; Side is the
	// Equip Spell's controller and only matters for the AI's own preference.
	(void)Side;
	if (!Card.IsValid() || !Card.bFaceUp || !Card.IsMonster())
	{
		return false;
	}
	if (Name == TEXT("Fusion Weapon") && (!Card.IsFusion() || Card.Data.Level > 6)) return false;
	if ((Name == TEXT("Burning Spear") || Name == TEXT("Salamandra")) && !Card.HasAttribute(TEXT("FIRE"))) return false;
	if (Name == TEXT("Gust Fan") && !Card.HasAttribute(TEXT("WIND"))) return false;
	if (Name == TEXT("Steel Shell") && !Card.HasAttribute(TEXT("WATER"))) return false;
	if (Name == TEXT("Power of Kaishin") && Card.Data.MonsterType != TEXT("Aqua")) return false;
	if (Name == TEXT("Cyber Shield") && !IsHarpieLady(Card) && !IsName(Card, TEXT("Harpie Lady Sisters"))) return false;
	return true;
}

bool FDuelEngine::HasEquipTarget(EDuelOwner Side, const FString& Name) const
{
	for (EDuelOwner FieldSide : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Card : SideRef(FieldSide).Monsters)
		{
			if (IsLegalEquipTarget(Card, Side, Name))
			{
				return true;
			}
		}
	}
	return false;
}

FDuelCard* FDuelEngine::ChooseEquipTarget(EDuelOwner Side, const FString& Name)
{
	FDuelCard* Best = nullptr;
	int32 BestAtk = -1;
	for (FDuelCard& Card : SideRef(Side).Monsters)
	{
		if (!IsLegalEquipTarget(Card, Side, Name)) continue;
		const int32 Atk = GetAtk(Card);
		if (Atk > BestAtk)
		{
			Best = &Card;
			BestAtk = Atk;
		}
	}
	return Best;
}

void FDuelEngine::QueueEquipTargetChoice(FDuelCard& Equip, EDuelOwner Side, const FString& Name)
{
	TArray<FDuelCard*> Targets;
	// Own monsters first so the default (and the AI's pick) prefers them.
	for (EDuelOwner FieldSide : { Side, Other(Side) })
	{
		for (FDuelCard& Card : SideRef(FieldSide).Monsters)
		{
			if (IsLegalEquipTarget(Card, Side, Name))
			{
				Targets.Add(&Card);
			}
		}
	}
	if (Targets.Num() == 0)
	{
		return;
	}
	if (Targets.Num() == 1)
	{
		AttachEquip(Equip, *Targets[0]);
		Log(FString::Printf(TEXT("%s equips to %s."), *Name, *CardName(*Targets[0])), TEXT("spell"));
		return;
	}

	FDuelChoiceRequest Request;
	Request.Type = EDuelChoiceType::SelectCard;
	Request.Prompt = FString::Printf(TEXT("Select the monster to equip with %s."), *Name);
	Request.Side = Side;
	Request.MinSelections = 1;
	Request.MaxSelections = 1;
	Request.SourceCardUid = Equip.Uid;
	Request.SourceCardId = Equip.Data.Id;
	Request.TargetZone = EDuelZone::Monster;

	int32 BestUid = 0;
	int32 BestAtk = -1;
	for (FDuelCard* Target : Targets)
	{
		const int32 Zone = FindMonsterZone(Target->Controller, Target->Uid);
		FDuelChoiceOption Option;
		Option.Id = Target->Uid;
		Option.Label = DescribeChoiceCard(*Target);
		Option.CardUid = Target->Uid;
		Option.CardId = Target->Data.Id;
		Option.Zone = EDuelZone::Monster;
		Option.ZoneIndex = Zone;
		Request.Options.Add(Option);
		const int32 Atk = GetAtk(*Target);
		if (Target->Controller == Side && Atk > BestAtk)
		{
			BestAtk = Atk;
			BestUid = Target->Uid;
		}
	}
	if (BestUid == 0 && Targets.Num() > 0)
	{
		BestUid = Targets[0]->Uid;
	}
	if (BestUid != 0)
	{
		Request.DefaultOptionIds.Add(BestUid);
	}

	const int32 EquipUid = Equip.Uid;
	const EDuelOwner EquipSide = Side;
	RequestChoice(Request, [this, EquipUid, EquipSide, Name](const FDuelChoiceRequest&, const TArray<int32>& OptionIds)
	{
		FDuelCard* LiveEquip = FindSpellTrap(EquipUid);
		if (!LiveEquip)
		{
			return;
		}

		FDuelCard* Target = OptionIds.Num() > 0 ? FindMonster(OptionIds[0]) : nullptr;
		if (Target && IsLegalEquipTarget(*Target, EquipSide, Name))
		{
			AttachEquip(*LiveEquip, *Target);
			Log(FString::Printf(TEXT("%s equips to %s."), *Name, *CardName(*Target)), TEXT("spell"));
			return;
		}

		// The chosen monster left the field before the choice resolved.  An
		// Equip Spell with no legal target is destroyed instead of lingering
		// face-up without an equipped monster.
		DestroySpellTrap(*LiveEquip, true);
		Log(FString::Printf(TEXT("%s has no legal target and is destroyed."), *Name), TEXT("destroy"));
	});
}

bool FDuelEngine::CanActivateSpellCard(const FDuelCard& Card)
{
	if (!Card.IsSpell() || bWinnerSet || !IsMainPhase() || Card.Controller != ActiveSide)
	{
		return false;
	}
	if (EffectRuntime && EffectRuntime->IsCardActivationLocked(Card))
	{
		return false;
	}
	if (bEnforceActivationTiming)
	{
		FString Reason;
		if (!IsActivationLegal(Card, GetCurrentTimingWindow(), &Reason))
		{
			return false;
		}
	}
	const FDuelSide& State = SideRef(Card.Controller);
	const bool bInHand = State.Hand.ContainsByPredicate([&Card](const FDuelCard& C) { return C.Uid == Card.Uid; });
	// A Spell that was Set first needs no zone and pays nothing for leaving the hand.
	const bool bSet = !bInHand && !Card.bFaceUp
		&& State.Spells.ContainsByPredicate([&Card](const FDuelCard& C) { return C.IsValid() && C.Uid == Card.Uid; });
	if ((!bInHand && !bSet) || (bInHand && !CanAffordHandPlay(Card.Controller)))
	{
		return false;
	}
	/** The hand without this card. */
	const int32 OtherHandCards = State.Hand.Num() - (bInHand ? 1 : 0);
	// Chain Energy is paid first, so the card's own cost has to be payable from what is left.
	const int32 PlayCost = EffectRuntime && bInHand ? EffectRuntime->GetHandPlayCost() : 0;
	const FString& Name = Card.Data.Name;
	const bool bFieldSpell = IsFieldSpellCard(Card);
	if (bInHand && !bFieldSpell && EmptySpellZone(Card.Controller) == INDEX_NONE)
	{
		return false;
	}

	const EDuelOwner Side = Card.Controller;
	const EDuelOwner Opp = Other(Side);

	if (IsFusionSpellName(Name))
	{
		return FindFusionOption(Side, Name, nullptr, nullptr);
	}
	if (IsRitualSpell(Card))
	{
		return CollectRitualOptions(Side, Card).Num() > 0;
	}
	if (Name == TEXT("Fissure"))
	{
		return ChooseMonster(Opp, [](const FDuelCard& C) { return C.bFaceUp; }, false) != nullptr;
	}
	if (Name == TEXT("Tribute to the Doomed"))
	{
		return OtherHandCards > 0 && CountMonsters(Side) + CountMonsters(Opp) > 0;
	}
	if (Name == TEXT("Book of Moon"))
	{
		return HasActivationRequirements(Card);
	}
	if (Name == TEXT("Monster Reincarnation"))
	{
		return OtherHandCards > 0
			&& State.Graveyard.ContainsByPredicate([](const FDuelCard& C) { return C.IsMonster(); });
	}
	if (Name == TEXT("Premature Burial"))
	{
		return State.LP > 800 + PlayCost && EmptyMonsterZone(Side) != INDEX_NONE
			&& State.Graveyard.ContainsByPredicate([this](const FDuelCard& C)
			{
				return C.IsMonster() && CanBeSpecialSummonedByEffect(C);
			});
	}
	if (Name == TEXT("Snatch Steal"))
	{
		return EmptyMonsterZone(Side) != INDEX_NONE
			&& ChooseMonster(Opp, [this](const FDuelCard& C)
			{
				return C.bFaceUp && !(EffectRuntime && EffectRuntime->IsControlLocked(C.Uid));
			}, true) != nullptr;
	}
	if (Name == TEXT("Autonomous Action Unit"))
	{
		return State.LP >= 1500 + PlayCost && EmptyMonsterZone(Side) != INDEX_NONE
			&& SideRef(Opp).Graveyard.ContainsByPredicate([this](const FDuelCard& C)
			{
				return C.IsMonster() && CanBeSpecialSummonedByEffect(C);
			});
	}
	if (Name == TEXT("Salvage"))
	{
		int32 Targets = 0;
		for (const FDuelCard& GraveCard : State.Graveyard)
		{
			if (GraveCard.IsMonster() && GraveCard.HasAttribute(TEXT("WATER")) && GraveCard.Data.Atk <= 1500)
			{
				++Targets;
			}
		}
		return Targets >= 2;
	}
	if (Name == TEXT("Heavy Storm") || Name == TEXT("Giant Trunade"))
	{
		for (EDuelOwner CheckSide : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			if (CountSpells(CheckSide) > 0) return true;
		}
		return false;
	}
	if (Name == TEXT("Nobleman of Extermination"))
	{
		for (EDuelOwner CheckSide : { Opp, Side })
		{
			for (const FDuelCard& Spell : SideRef(CheckSide).Spells) if (Spell.IsValid() && !Spell.bFaceUp) return true;
		}
		return false;
	}
	if (Name == TEXT("Special Hurricane"))
	{
		return OtherHandCards > 0;
	}
	if (Name == TEXT("Transcendent Wings"))
	{
		const bool bLv10InHand = FindMonsterInHand(Side, TEXT("Winged Kuriboh LV10")) != nullptr;
		int32 HandCostCards = bInHand ? 0 : 1;
		for (const FDuelCard& HandCard : State.Hand)
		{
			if (!bLv10InHand || !IsName(HandCard, TEXT("Winged Kuriboh LV10"))) ++HandCostCards;
		}
		// Tributing Winged Kuriboh frees its own Monster Zone, so a full board is
		// still a legal activation when Kuriboh is the tribute.
		return HandCostCards >= 2 && !(EffectRuntime && EffectRuntime->IsTributeLocked())
			&& FindMonsterByName(Side, TEXT("Winged Kuriboh")) != nullptr
			&& (bLv10InHand || FindCardInDeck(Side, TEXT("Winged Kuriboh LV10")) != nullptr);
	}
	if (Name == TEXT("Elegant Egotist"))
	{
		const auto IsHarpie = [this](const FDuelCard& Monster) { return Monster.IsValid() && Monster.bFaceUp && IsHarpieLady(Monster); };
		if (!(State.Monsters.ContainsByPredicate(IsHarpie) || SideRef(Opp).Monsters.ContainsByPredicate(IsHarpie)) || EmptyMonsterZone(Side) == INDEX_NONE)
		{
			return false;
		}
		for (const FString& HarpieName : { FString(TEXT("Harpie Lady Sisters")),
			FString(TEXT("Harpie Lady")), FString(TEXT("Cyber Harpie Lady")) })
		{
			if (FindMonsterInHand(Side, HarpieName) || FindCardInDeck(Side, HarpieName))
			{
				return true;
			}
		}
		return false;
	}
	if (Name == TEXT("Pot of Greed") || Name == TEXT("Graceful Charity") || Name == TEXT("Upstart Goblin"))
	{
		return State.Deck.Num() > 0;
	}
	if (Name == TEXT("Card Destruction"))
	{
		return OtherHandCards > 0 || SideRef(Opp).Hand.Num() > 0;
	}
	if (Name == TEXT("Sparks"))
	{
		return true;
	}
	if (Name == TEXT("Token Thanksgiving"))
	{
		const auto IsToken = [](const FDuelCard& C) { return C.IsValid() && C.bToken; };
		return State.Monsters.ContainsByPredicate(IsToken) || SideRef(Opp).Monsters.ContainsByPredicate(IsToken);
	}
	if (IsEquipName(Name))
	{
		return HasEquipTarget(Side, Name);
	}
	if (EffectRuntime && EffectRuntime->HasEquipStatScript(Card.Data.Id)
		&& !EffectRuntime->HasLegalEquipTarget(Card))
	{
		return false;
	}
	// A card without an effect in this game is not worth throwing away.
	if (!HasCardEffect(Card)) return false;
	// A scripted Spell needs a target and a payable cost, like any other.
	return !EffectRuntime || EffectRuntime->CanActivateScriptNow(Card, true);
}

void FDuelEngine::ResolveReviveSpell(FDuelCard& Spell, EDuelOwner Side, EDuelOwner GraveOwner,
	int32 LpCost, const TCHAR* Reason)
{
	PayLp(Side, LpCost, Reason);
	if (bWinnerSet)
	{
		return;
	}
	TArray<int32> Uids;
	int32 BestUid = 0;
	int32 BestAtk = TNumericLimits<int32>::Lowest();
	for (const FDuelCard& GraveCard : SideRef(GraveOwner).Graveyard)
	{
		if (GraveCard.IsMonster() && CanBeSpecialSummonedByEffect(GraveCard))
		{
			Uids.Add(GraveCard.Uid);
			if (GraveCard.Data.Atk > BestAtk)
			{
				BestAtk = GraveCard.Data.Atk;
				BestUid = GraveCard.Uid;
			}
		}
	}
	if (Uids.Num() == 0)
	{
		return;
	}
	const int32 SpellUid = Spell.Uid;
	const FString ReasonText = Reason;
	ChooseCardsFor(Side, Spell, FString::Printf(TEXT("Choose a monster in the Graveyard to Special Summon with %s."), Reason),
		Uids, 1, { BestUid }, [this, SpellUid, Side, ReasonText](const TArray<int32>& Picked)
		{
			if (Picked.Num() > 0)
			{
				ReviveFromGraveyard(SpellUid, Side, Picked[0], ReasonText, true);
			}
		});
}

void FDuelEngine::ResolveSpell(FDuelCard& Card)
{
	const EDuelOwner Side = Card.Controller;
	const EDuelOwner Opp = Other(Side);
	FDuelSide& State = SideRef(Side);
	const FString Name = Card.Data.Name;

	const FDuelCard Source = Card;
	const int32 SourceUid = Card.Uid;
	if (Name == TEXT("Pot of Greed"))
	{
		Draw(Side, 2);
	}
	else if (Name == TEXT("Graceful Charity"))
	{
		Draw(Side, 3);
		if (!bWinnerSet) DiscardChosen(Side, Source, 2, TEXT("Graceful Charity"), nullptr);
	}
	else if (Name == TEXT("Upstart Goblin"))
	{
		Draw(Side, 1);
		if (!bWinnerSet) GainLp(Opp, 1000, TEXT("Upstart Goblin"));
	}
	else if (Name == TEXT("Card Destruction"))
	{
		// Both players discard and then draw simultaneously.  Decide the
		// deck-out result before either side draws so the outcome does not
		// depend on which side is processed first: if both decks are too
		// small this is a draw, and only a single short deck is a loss.
		const int32 CasterDrawCount = State.Hand.Num();
		const int32 OtherDrawCount = SideRef(Opp).Hand.Num();
		const bool bCasterShort = CasterDrawCount > 0 && State.Deck.Num() < CasterDrawCount;
		const bool bOtherShort = OtherDrawCount > 0 && SideRef(Opp).Deck.Num() < OtherDrawCount;
		auto DiscardHandToGrave = [this](EDuelOwner DestroySide) -> int32
		{
			FDuelSide& HandSide = SideRef(DestroySide);
			TArray<FDuelCard> HandCopy = HandSide.Hand;
			HandSide.Hand.Reset();
			for (const FDuelCard& HandCard : HandCopy)
			{
				EmitVisual(EDuelVisualEventType::Discard, DestroySide, &HandCard, 0, TEXT("CARD DESTRUCTION"));
				MoveToGrave(HandCard, TEXT("Card Destruction"), false);
				if (bWinnerSet)
				{
					break;
				}
			}
			Log(FString::Printf(TEXT("%s %d cards."), *SideDoes(HandSide.Owner, TEXT("discard")), HandCopy.Num()), TEXT("discard"));
			return HandCopy.Num();
		};
		if (bCasterShort && bOtherShort)
		{
			// Resolve both discards before ending the duel so the final hands,
			// Graveyards and leave-Graveyard triggers are complete.  The
			// deck-out outcome itself is still a draw.
			DiscardHandToGrave(EDuelOwner::Player);
			if (!bWinnerSet)
			{
				DiscardHandToGrave(EDuelOwner::Opponent);
			}
			if (!bWinnerSet)
			{
				EndDuelAsDraw(TEXT("Both duelists ran out of cards to draw."));
			}
			return;
		}
		// Mirror the both-short ordering: discard both hands before resolving
		// either draw, so a one-sided deck-out cannot end the duel with the
		// other hand still unprocessed.
		const int32 PlayerDrawCount = DiscardHandToGrave(EDuelOwner::Player);
		const int32 OpponentDrawCount = bWinnerSet ? 0 : DiscardHandToGrave(EDuelOwner::Opponent);
		if (!bWinnerSet && PlayerDrawCount > 0)
		{
			Draw(EDuelOwner::Player, PlayerDrawCount);
		}
		if (!bWinnerSet && OpponentDrawCount > 0)
		{
			Draw(EDuelOwner::Opponent, OpponentDrawCount);
		}
	}
	else if (Name == TEXT("Heavy Storm"))
	{
		Log(TEXT("Heavy Storm destroys all Spell and Trap Cards."), TEXT("spell"));
		DestroyAllSpellTraps(true);
		return;
	}
	else if (Name == TEXT("Giant Trunade"))
	{
		Log(TEXT("Giant Trunade returns all Spell and Trap Cards to the hand."), TEXT("spell"));
		ReturnAllSpellTrapsToHand(Card.Uid);
		return;
	}
	else if (Name == TEXT("Fissure"))
	{
		if (const FDuelCard* Weakest = ChooseMonster(Opp, [](const FDuelCard& C) { return C.bFaceUp; }, false))
		{
			TArray<int32> Uids;
			for (const FDuelCard& Monster : SideRef(Opp).Monsters)
			{
				if (Monster.IsValid() && Monster.bFaceUp && GetAtk(Monster) == GetAtk(*Weakest)) Uids.Add(Monster.Uid);
			}
			ChooseCardsFor(Side, Source, TEXT("These monsters share the lowest ATK. Choose the one to destroy with Fissure."), Uids, 1, { Weakest->Uid },
				[this](const TArray<int32>& Picked)
				{
					FDuelCard* Target = Picked.Num() > 0 ? FindMonster(Picked[0]) : nullptr;
					if (!Target) return;
					Log(FString::Printf(TEXT("Fissure destroys %s."), *CardName(*Target)), TEXT("spell"));
					DestroyMonster(*Target, false, nullptr, false, TEXT("Fissure"));
				});
		}
	}
	else if (Name == TEXT("Tribute to the Doomed"))
	{
		DiscardChosen(Side, Source, 1, TEXT("Tribute to the Doomed"), [this, Side, Opp, Source]()
		{
			TArray<int32> Uids;
			for (EDuelOwner FieldSide : { Opp, Side })
			{
				for (const FDuelCard& Monster : SideRef(FieldSide).Monsters)
				{
					if (Monster.IsValid()) Uids.Add(Monster.Uid);
				}
			}
			const FDuelCard* Best = ChooseMonster(Opp, [](const FDuelCard&) { return true; }, true);
			ChooseCardsFor(Side, Source, TEXT("Choose a monster to destroy with Tribute to the Doomed."), Uids, 1,
				{ Best ? Best->Uid : 0 }, [this](const TArray<int32>& Picked)
				{
					FDuelCard* Target = Picked.Num() > 0 ? FindMonster(Picked[0]) : nullptr;
					if (Target)
					{
						Log(FString::Printf(TEXT("Tribute to the Doomed destroys %s."), *CardName(*Target)), TEXT("spell"));
						DestroyMonster(*Target, false, nullptr, false, TEXT("Tribute to the Doomed"));
					}
				});
		});
	}
	else if (Name == TEXT("Book of Moon"))
	{
		TArray<int32> Uids;
		for (EDuelOwner FieldSide : { Opp, Side })
		{
			for (const FDuelCard& Monster : SideRef(FieldSide).Monsters)
			{
				if (Monster.IsValid() && Monster.bFaceUp) Uids.Add(Monster.Uid);
			}
		}
		const FDuelCard* Best = ChooseMonster(Opp, [](const FDuelCard& C) { return C.bFaceUp; }, true);
		ChooseCardsFor(Side, Source, TEXT("Choose a face-up monster to flip face-down with Book of Moon."), Uids, 1,
			{ Best ? Best->Uid : 0 }, [this](const TArray<int32>& Picked)
			{
				FDuelCard* Target = Picked.Num() > 0 ? FindMonster(Picked[0]) : nullptr;
				if (Target && Target->bFaceUp)
				{
					Target->bFaceUp = false;
					Target->Position = EDuelPosition::Defense;
					Target->SetTurn = TurnNumber;
					Log(FString::Printf(TEXT("Book of Moon sets %s face-down."), *CardName(*Target)), TEXT("spell"));
					EmitVisual(EDuelVisualEventType::Position, Target->Controller, Target, 0, TEXT("BOOK OF MOON: SET"));
				}
			});
	}
	else if (Name == TEXT("Premature Burial"))
	{
		ResolveReviveSpell(Card, Side, Side, 800, TEXT("Premature Burial"));
	}
	else if (Name == TEXT("Snatch Steal"))
	{
		TArray<int32> Uids;
		for (const FDuelCard& Monster : SideRef(Opp).Monsters)
		{
			if (Monster.IsValid() && Monster.bFaceUp && !(EffectRuntime && EffectRuntime->IsControlLocked(Monster.Uid))) Uids.Add(Monster.Uid);
		}
		const FDuelCard* Best = ChooseMonster(Opp, [](const FDuelCard& C) { return C.bFaceUp; }, true);
		ChooseCardsFor(Side, Source, TEXT("Choose an opponent's face-up monster to take with Snatch Steal."), Uids, 1,
			{ Best ? Best->Uid : 0 }, [this, Side, SourceUid](const TArray<int32>& Picked)
			{
				const int32 TargetUid = Picked.Num() > 0 ? Picked[0] : 0;
				FDuelCard* Spell = FindSpellTrap(SourceUid);
				if (TargetUid != 0 && Spell && TakeControl(TargetUid, Side))
				{
					Spell->EquippedToUid = TargetUid;
				}
			});
	}
	else if (Name == TEXT("Autonomous Action Unit"))
	{
		ResolveReviveSpell(Card, Side, Opp, 1500, TEXT("Autonomous Action Unit"));
	}
	else if (Name == TEXT("Monster Reincarnation"))
	{
		DiscardChosen(Side, Source, 1, TEXT("Monster Reincarnation"), [this, Side, Source]()
		{
			TArray<int32> Uids;
			int32 BestUid = 0;
			int32 BestAtk = TNumericLimits<int32>::Lowest();
			for (const FDuelCard& GraveCard : SideRef(Side).Graveyard)
			{
				if (!GraveCard.IsMonster()) continue;
				Uids.Add(GraveCard.Uid);
				if (GraveCard.Data.Atk > BestAtk)
				{
					BestAtk = GraveCard.Data.Atk;
					BestUid = GraveCard.Uid;
				}
			}
			ChooseCardsFor(Side, Source, TEXT("Choose a monster in your Graveyard to add to your hand."), Uids, 1,
				{ BestUid }, [this, Side](const TArray<int32>& Picked)
				{
					FDuelCard Copy;
					if (Picked.Num() > 0 && RemoveFromZone(Copy, Picked[0]))
					{
						EmitVisual(EDuelVisualEventType::Search, Side, &Copy, 0, TEXT("MONSTER REINCARNATION"));
						SideRef(Side).Hand.Add(Copy);
						Log(FString::Printf(TEXT("Monster Reincarnation returns %s to the hand."), *CardName(Copy)), TEXT("spell"));
					}
				});
		});
	}
	else if (Name == TEXT("Salvage"))
	{
		TArray<int32> FoundUids;
		for (const FDuelCard& GraveCard : State.Graveyard)
		{
			if (GraveCard.IsMonster() && GraveCard.HasAttribute(TEXT("WATER")) && GraveCard.Data.Atk <= 1500)
			{
				FoundUids.Add(GraveCard.Uid);
			}
		}
		TArray<int32> Defaults;
		for (int32 I = 0; I < FoundUids.Num() && I < 2; ++I)
		{
			Defaults.Add(FoundUids[I]);
		}
		ChooseCardsFor(Side, Source, TEXT("Choose 2 WATER monsters with 1500 or less ATK to add to your hand."),
			FoundUids, 2, Defaults, [this, Side](const TArray<int32>& Picked)
			{
				for (int32 FoundUid : Picked)
				{
					FDuelCard Copy;
					if (RemoveFromZone(Copy, FoundUid))
					{
						EmitVisual(EDuelVisualEventType::Search, Side, &Copy, 0, TEXT("SALVAGE"));
						SideRef(Side).Hand.Add(Copy);
						Log(FString::Printf(TEXT("Salvage adds %s to the hand."), *CardName(Copy)), TEXT("spell"));
					}
				}
			});
	}
	else if (Name == TEXT("Nobleman of Extermination"))
	{
		TArray<int32> SetUids;
		for (EDuelOwner FieldSide : { Opp, Side })
		{
			for (const FDuelCard& Spell : SideRef(FieldSide).Spells) if (Spell.IsValid() && !Spell.bFaceUp) SetUids.Add(Spell.Uid);
		}
		ChooseCardsFor(Side, Source, TEXT("Choose a Set card to banish with Nobleman of Extermination."),
			SetUids, 1, SetUids, [this](const TArray<int32>& Picked)
		{
		const FDuelCard* Picked0 = Picked.Num() > 0 ? FindSpellTrap(Picked[0]) : nullptr;
		const int32 TargetUid = Picked0 ? Picked0->Uid : 0;
		const bool bTargetWasTrap = Picked0 && Picked0->IsTrap();
		const FString TargetName = Picked0 ? Picked0->Data.Name : FString();
		if (TargetUid != 0)
		{
			FDuelCard Copy;
			if (RemoveFromZone(Copy, TargetUid))
			{
				MoveToBanished(Copy);
				Log(FString::Printf(TEXT("Nobleman of Extermination banishes %s."), *TargetName), TEXT("spell"));
				if (bTargetWasTrap)
				{
					for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
					{
						TArray<FDuelCard> Removed;
						for (int32 I = SideRef(Owner).Deck.Num() - 1; I >= 0; --I)
						{
							if (SideRef(Owner).Deck[I].IsTrap() && SideRef(Owner).Deck[I].Data.Name == TargetName)
							{
								Removed.Add(SideRef(Owner).Deck[I]);
								SideRef(Owner).Deck.RemoveAt(I);
							}
						}
						for (const FDuelCard& RemovedCard : Removed) MoveToBanished(RemovedCard);
						ShuffleSide(SideRef(Owner));
					}
				}
			}
		}
		});
	}
	else if (Name == TEXT("Special Hurricane"))
	{
		DiscardChosen(Side, Source, 1, TEXT("Special Hurricane"), [this]()
		{
		TArray<int32> Uids;
		for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Monster : SideRef(Owner).Monsters)
			{
				if (Monster.IsValid() && Monster.bSpecialSummoned) Uids.Add(Monster.Uid);
			}
		}
		for (int32 Uid : Uids)
		{
			if (bWinnerSet)
			{
				break;
			}
			if (FDuelCard* Monster = FindMonster(Uid)) DestroyMonster(*Monster, false, nullptr, false, TEXT("Special Hurricane"));
		}
		});
	}
	else if (Name == TEXT("Transcendent Wings"))
	{
		// Send exactly two other cards; Winged Kuriboh LV10 must stay available
		// to be Special Summoned by this effect.
		TArray<int32> CostUids;
		TArray<const FDuelCard*> CostCards;
		for (const FDuelCard& HandCard : State.Hand)
		{
			if (!IsName(HandCard, TEXT("Winged Kuriboh LV10")))
			{
				CostUids.Add(HandCard.Uid);
				CostCards.Add(&HandCard);
			}
		}
		TArray<int32> Defaults;
		for (int32 Pick = 0; Pick < 2 && CostCards.Num() > 0; ++Pick)
		{
			int32 BestIndex = 0;
			int32 BestValue = TNumericLimits<int32>::Max();
			for (int32 I = 0; I < CostCards.Num(); ++I)
			{
				const int32 Value = AiCardValue(*CostCards[I]);
				if (Value < BestValue)
				{
					BestValue = Value;
					BestIndex = I;
				}
			}
			Defaults.Add(CostCards[BestIndex]->Uid);
			CostCards.RemoveAt(BestIndex);
		}
		ChooseCardsFor(Side, Source, TEXT("Choose 2 cards to send to the Graveyard for Transcendent Wings."),
			CostUids, 2, Defaults, [this, Side](const TArray<int32>& Picked)
		{
		FDuelSide& WingState = SideRef(Side);
		for (int32 CostUid : Picked)
		{
			const int32 HandIndex = WingState.Hand.IndexOfByPredicate([CostUid](const FDuelCard& C) { return C.Uid == CostUid; });
			if (HandIndex == INDEX_NONE) continue;
			FDuelCard CostCard = WingState.Hand[HandIndex];
			WingState.Hand.RemoveAt(HandIndex);
			EmitVisual(EDuelVisualEventType::Discard, Side, &CostCard, 0, TEXT("TRANSCENDENT WINGS"));
			TGuardValue<bool> Cost(bDiscardIsCost, true);
			MoveToGrave(CostCard, TEXT("discard"), false);
			Log(FString::Printf(TEXT("%s %s for Transcendent Wings."), *SideDoes(WingState.Owner, TEXT("discard")), *CardName(CostCard)), TEXT("discard"));
		}
		FDuelCard* Kuriboh = FindMonsterByName(Side, TEXT("Winged Kuriboh"));
		if (Kuriboh && Kuriboh->bFaceUp)
		{
			FDuelCard* Lv10 = FindMonsterInHand(Side, TEXT("Winged Kuriboh LV10"));
			bool bFromDeck = false;
			if (!Lv10)
			{
				Lv10 = FindCardInDeck(Side, TEXT("Winged Kuriboh LV10"));
				bFromDeck = true;
			}
			const int32 KuribohUid = Kuriboh->Uid;
			const int32 Lv10Uid = Lv10 ? Lv10->Uid : 0;
			FDuelCard TributeCopy;
			if (RemoveFromZone(TributeCopy, KuribohUid))
			{
				CleanupEquips(TributeCopy);
				MoveToGrave(TributeCopy, TEXT("tribute"), true);
			}
			FDuelCard SummonCopy;
			if (Lv10Uid != 0 && RemoveFromZone(SummonCopy, Lv10Uid))
			{
				if (PlaceMonster(Side, SummonCopy, true, EDuelPosition::Attack))
				{
					Log(FString::Printf(TEXT("Transcendent Wings Special Summons Winged Kuriboh LV10 from the %s."),
						bFromDeck ? TEXT("Deck") : TEXT("hand")), TEXT("spell"));
					ChooseSummonPosition(Side, Lv10Uid, [this](FDuelCard& Placed) { OnSummon(Placed, true); });
				}
				else
				{
					MoveToGrave(SummonCopy, TEXT("no monster zone"), false);
				}
			}
		}
		});
	}
	else if (Name == TEXT("Elegant Egotist"))
	{
		SpecialSummonHarpieSisters(Side, Card);
	}
	else if (IsRitualSpell(Card))
	{
		PerformRitualFor(Side, Card);
	}
	else if (Name == TEXT("Sparks"))
	{
		InflictDamage(Opp, 200, TEXT("Sparks"));
	}
	else if (Name == TEXT("Token Thanksgiving"))
	{
		TArray<int32> Tokens;
		for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			for (const FDuelCard& Monster : SideRef(Owner).Monsters) if (Monster.IsValid() && Monster.bToken) Tokens.Add(Monster.Uid);
		}
		int32 Destroyed = 0;
		for (int32 Uid : Tokens)
		{
			FDuelCard* Token = FindMonster(Uid);
			if (Token && DestroyMonster(*Token, false, nullptr, false, TEXT("Token Thanksgiving"))) ++Destroyed;
			if (bWinnerSet) return;
		}
		if (Destroyed > 0) GainLp(Side, Destroyed * 800, TEXT("Token Thanksgiving"));
	}
	else if (IsFusionSpellName(Name))
	{
		PerformFusionFor(Side, Card, Name);
	}
	else if (IsEquipName(Name))
	{
		QueueEquipTargetChoice(Card, Side, Name);
	}
	else
	{
		Log(FString::Printf(TEXT("%s resolves."), *Name), TEXT("spell"));
	}
}

bool FDuelEngine::ActivateSpell(int32 Uid, FString& OutError)
{
	if (CanPlayerAct() && Phase == EDuelPhase::Battle)
	{
		const FDuelCard* QuickCard = Player.Hand.FindByPredicate([Uid](const FDuelCard& C) { return C.Uid == Uid; });
		if (QuickCard && QuickCard->IsSpell() && QuickCard->Data.Subtype == TEXT("Quick-Play"))
		{
			return ActivateQuickPlayFromHand(Uid, OutError);
		}
	}
	if (!CanPlayerAct() || !IsMainPhase())
	{
		OutError = TEXT("You cannot activate a Spell right now.");
		return false;
	}
	FDuelCard* HandCard = nullptr;
	for (FDuelCard& Card : Player.Hand)
	{
		if (Card.Uid == Uid) { HandCard = &Card; break; }
	}
	if (!HandCard || !CanActivateSpellCard(*HandCard))
	{
		OutError = HandCard && !HasCardEffect(*HandCard) ? CardName(*HandCard) + TEXT(" has no effect in this game yet.")
			: FString(TEXT("That Spell cannot be activated right now."));
		return false;
	}
	if (bEnforceActivationTiming)
	{
		FString Reason;
		if (!IsActivationLegal(*HandCard, GetCurrentTimingWindow(), &Reason))
		{
			OutError = Reason.IsEmpty() ? TEXT("That Spell cannot be activated in this timing window.") : Reason;
			return false;
		}
	}
	const FString Name = HandCard->Data.Name;
	const bool bFieldSpell = IsFieldSpellCard(*HandCard);
	FDuelCard Copy;
	if (!RemoveFromZone(Copy, Uid))
	{
		OutError = TEXT("The card is no longer in your hand.");
		return false;
	}
	PayHandPlayCost(EDuelOwner::Player);

	if (TryCounterSpell(EDuelOwner::Player, EDuelOwner::Opponent, &Copy))
	{
		MoveToGrave(Copy, TEXT("countered"), false);
		return true;
	}

	Log(FString::Printf(TEXT("You activate %s."), *Name), TEXT("spell"));
	if (!PlaceSpellTrap(EDuelOwner::Player, Copy, true, bFieldSpell))
	{
		MoveToGrave(Copy, TEXT("no spell trap zone"), false);
		OutError = TEXT("There is no room in your Spell & Trap Zone.");
		return false;
	}

	if (FDuelCard* Placed = FindSpellTrap(Uid))
	{
		FDuelVisualEvent& SpellEvent = EmitVisual(EDuelVisualEventType::Spell, EDuelOwner::Player, Placed, 0, Name);
		SpellEvent.Zone = FindSpellZone(EDuelOwner::Player, Uid);
		OnSpellActivated(*Placed);
		++ResultStats.SpellsActivated;
		ResolveSpell(*Placed);
	}
	if (EffectRuntime && !bWinnerSet)
	{
		if (FDuelCard* Live = FindSpellTrap(Uid))
		{
			EffectRuntime->OnActivate(*Live);
		}
	}
	CheckWinner();
	// Run the one-shot cleanup even when the resolution ended the duel: the
	// helper skips persistent/Field cards, so this only moves the resolved
	// Spell off the final board.
	CleanupResolvedChainCard(Uid);
	OfferOwnTurnResponses();
	return true;
}

bool FDuelEngine::SetSpellTrap(int32 Uid, FString& OutError)
{
	if (!CanPlayerAct() || !IsMainPhase())
	{
		OutError = TEXT("You cannot Set a card right now.");
		return false;
	}
	FDuelCard* HandCard = nullptr;
	for (FDuelCard& Card : Player.Hand)
	{
		if (Card.Uid == Uid) { HandCard = &Card; break; }
	}
	if (!HandCard || (!HandCard->IsTrap() && (!HandCard->IsSpell() || IsFieldSpellCard(*HandCard)))
		|| EmptySpellZone(EDuelOwner::Player) == INDEX_NONE || !CanAffordHandPlay(EDuelOwner::Player))
	{
		OutError = TEXT("That card cannot be Set.");
		return false;
	}
	FDuelCard Copy;
	if (!RemoveFromZone(Copy, Uid))
	{
		OutError = TEXT("The card is no longer in your hand.");
		return false;
	}
	if (!PlaceSpellTrap(EDuelOwner::Player, Copy, false, false))
	{
		MoveToHand(Copy);
		OutError = TEXT("There is no room in your Spell & Trap Zone.");
		return false;
	}
	Log(FString::Printf(TEXT("You Set a card face-down.")), TEXT("set"));
	FDuelVisualEvent& SetEvent = EmitVisual(EDuelVisualEventType::SetCard, EDuelOwner::Player, &Copy, 0, TEXT("Set Card"), true);
	SetEvent.Zone = FindSpellZone(EDuelOwner::Player, Uid);
	PayHandPlayCost(EDuelOwner::Player);
	return true;
}

bool FDuelEngine::ActivateSetTrap(int32 Uid, FString& OutError)
{
	if (!CanPlayerAct() || (!IsMainPhase() && Phase != EDuelPhase::Battle))
	{
		OutError = TEXT("You cannot activate a Trap right now.");
		return false;
	}
	FDuelCard* Trap = FindSpellTrap(Uid);
	if (!Trap || Trap->Controller != EDuelOwner::Player || Trap->bFaceUp || IsSetTooRecently(*Trap))
	{
		OutError = TEXT("That Trap cannot be activated right now.");
		return false;
	}
	if (Trap->IsSpell())
	{
		// The board uses one "activate Set card" action for both kinds.
		return ActivateSetSpell(Uid, OutError);
	}
	if (bEnforceActivationTiming || Phase == EDuelPhase::Battle)
	{
		FString Reason;
		if (!IsActivationLegal(*Trap, GetCurrentTimingWindow(), &Reason))
		{
			OutError = Reason.IsEmpty() ? TEXT("That Trap cannot be activated in this timing window.") : Reason;
			return false;
		}
	}
	if (!IsManualTrapCard(*Trap))
	{
		OutError = UsesPlayerResponseWindows()
			? TEXT("That Trap answers a specific event; you will be asked when it can respond.")
			: TEXT("That Trap activates automatically at the correct timing.");
		return false;
	}
	if (!HasActivationRequirements(*Trap))
	{
		OutError = HasCardEffect(*Trap) ? FString(TEXT("That Trap's activation requirements are not met."))
			: CardName(*Trap) + TEXT(" has no effect in this game yet.");
		return false;
	}
	const bool bActivated = ActivateTrapInternal(*Trap, EDuelOwner::Player, false);
	if (bActivated) OfferOwnTurnResponses();
	return bActivated;
}

bool FDuelEngine::ActivateQuickPlayFromHand(int32 Uid, FString& OutError)
{
	if (!CanPlayerAct() || (!IsMainPhase() && Phase != EDuelPhase::Battle))
	{
		OutError = TEXT("A Quick-Play Spell cannot be activated right now.");
		return false;
	}
	FDuelCard* HandCard = nullptr;
	for (FDuelCard& Card : Player.Hand)
	{
		if (Card.Uid == Uid)
		{
			HandCard = &Card;
			break;
		}
	}
	if (!HandCard || !HandCard->IsSpell() || HandCard->Data.Subtype != TEXT("Quick-Play"))
	{
		OutError = TEXT("That card is not a Quick-Play Spell in your hand.");
		return false;
	}
	if (EmptySpellZone(EDuelOwner::Player) == INDEX_NONE)
	{
		OutError = TEXT("There is no room in your Spell & Trap Zone.");
		return false;
	}
	if (!CanAffordHandPlay(EDuelOwner::Player))
	{
		OutError = TEXT("You cannot pay the Life Points this card demands.");
		return false;
	}
	FString Reason;
	if (!IsActivationLegal(*HandCard, GetCurrentTimingWindow(), &Reason))
	{
		OutError = Reason.IsEmpty() ? TEXT("That Quick-Play Spell cannot be activated in this timing window.") : Reason;
		return false;
	}
	// During the Main Phase the card-specific legality checks are still applied.
	// During the Battle Phase the legacy validator does not run, so the timing
	// layer plus the Quick-Play type check are the only guards.
	if (IsMainPhase() && !CanActivateSpellCard(*HandCard))
	{
		OutError = TEXT("That Quick-Play Spell cannot be activated right now.");
		return false;
	}
	if (!IsMainPhase() && (!HasActivationRequirements(*HandCard)
		|| (EffectRuntime && EffectRuntime->IsCardActivationLocked(*HandCard))))
	{
		OutError = TEXT("That Quick-Play Spell has no legal target right now.");
		return false;
	}

	const FString Name = HandCard->Data.Name;
	FDuelCard Copy;
	if (!RemoveFromZone(Copy, Uid))
	{
		OutError = TEXT("The card is no longer in your hand.");
		return false;
	}
	PayHandPlayCost(EDuelOwner::Player);
	if (TryCounterSpell(EDuelOwner::Player, EDuelOwner::Opponent, &Copy))
	{
		MoveToGrave(Copy, TEXT("countered"), false);
		return true;
	}
	Log(FString::Printf(TEXT("You activate %s."), *Name), TEXT("spell"));
	if (!PlaceSpellTrap(EDuelOwner::Player, Copy, true, false))
	{
		MoveToGrave(Copy, TEXT("no spell trap zone"), false);
		OutError = TEXT("There is no room in your Spell & Trap Zone.");
		return false;
	}
	if (FDuelCard* Placed = FindSpellTrap(Uid))
	{
		FDuelVisualEvent& SpellEvent = EmitVisual(EDuelVisualEventType::Spell, EDuelOwner::Player, Placed, 0, Name);
		SpellEvent.Zone = FindSpellZone(EDuelOwner::Player, Uid);
		OnSpellActivated(*Placed);
		++ResultStats.SpellsActivated;
		ResolveSpell(*Placed);
	}
	if (EffectRuntime && !bWinnerSet)
	{
		if (FDuelCard* Live = FindSpellTrap(Uid))
		{
			EffectRuntime->OnActivate(*Live);
		}
	}
	CheckWinner();
	// Same rationale as ActivateSpell: a one-shot Quick-Play still resolves to
	// the Graveyard when its effect ends the duel.
	CleanupResolvedChainCard(Uid);
	OfferOwnTurnResponses();
	return true;
}

bool FDuelEngine::ActivateSetSpell(int32 Uid, FString& OutError)
{
	if (!CanPlayerAct() || (!IsMainPhase() && Phase != EDuelPhase::Battle))
	{
		OutError = TEXT("A Set Spell cannot be activated right now.");
		return false;
	}
	FDuelCard* Card = FindSpellTrap(Uid);
	if (!Card || Card->Controller != EDuelOwner::Player || Card->bFaceUp
		|| IsSetTooRecently(*Card) || !Card->IsSpell())
	{
		OutError = TEXT("That Set card is not a Spell you can activate.");
		return false;
	}
	if (Card->Data.Subtype != TEXT("Quick-Play"))
	{
		if (!CanActivateSpellCard(*Card))
		{
			OutError = TEXT("That Spell cannot be activated right now.");
			return false;
		}
		const bool bNormalActivated = ActivateSetSpellInternal(Uid, OutError);
		if (bNormalActivated) OfferOwnTurnResponses();
		return bNormalActivated;
	}
	FString Reason;
	if (!IsActivationLegal(*Card, GetCurrentTimingWindow(), &Reason))
	{
		OutError = Reason.IsEmpty() ? TEXT("That Quick-Play Spell cannot be activated in this timing window.") : Reason;
		return false;
	}
	if (EffectRuntime && EffectRuntime->IsCardActivationLocked(*Card))
	{
		OutError = TEXT("Spell activation is currently locked.");
		return false;
	}
	if (!HasActivationRequirements(*Card))
	{
		OutError = TEXT("That Quick-Play Spell has no legal target right now.");
		return false;
	}
	const bool bActivated = ActivateSetSpellInternal(Uid, OutError);
	if (bActivated) OfferOwnTurnResponses();
	return bActivated;
}

bool FDuelEngine::ActivateTrapInternal(FDuelCard& Trap, EDuelOwner Side, bool bAutomatic)
{
	if (bWinnerSet || !Trap.IsValid())
	{
		return false;
	}
	if (EffectRuntime && EffectRuntime->IsCardActivationLocked(Trap))
	{
		Log(FString::Printf(TEXT("%s cannot be activated because Trap activation is locked."), *Trap.Data.Name), TEXT("trap"));
		return false;
	}
	const int32 Uid = Trap.Uid;
	const FString Name = Trap.Data.Name;
	if (Other(Side) == EDuelOwner::Player && UsesPlayerResponseWindows())
	{
		// The player may answer the opponent's Trap (Seven Tools of the
		// Bandit, or any legal Set card) before it resolves.
		OfferResponsesToOpponentTrap(Uid, [this, Uid, Side, Name](bool bNegated, bool bRevealed)
		{
			if (bWinnerSet)
			{
				return;
			}
			if (bNegated)
			{
				if (FDuelCard* Negated = FindSpellTrap(Uid))
				{
					DestroySpellTrap(*Negated, true);
				}
				Log(FString::Printf(TEXT("%s is negated."), *Name), TEXT("trap"));
				return;
			}
			FDuelCard* Live = FindSpellTrap(Uid);
			if (!Live)
			{
				const FDuelCard* Gone = FindCard(Uid);
				if (Gone && !IsPersistentSpellTrap(*Gone))
				{
					// Destroyed in the chain: a one-shot Trap still resolves.
					FDuelCard ChainedCopy = *Gone;
					ResolveTrap(ChainedCopy);
					if (EffectRuntime && !bWinnerSet && FindCard(Uid))
					{
						EffectRuntime->OnActivate(ChainedCopy);
					}
					CheckWinner();
					return;
				}
				Log(FString::Printf(TEXT("%s left the field before it resolved."), *Name), TEXT("trap"));
				return;
			}
			if (!bRevealed)
			{
				RevealActivatedTrap(*Live, Side);
			}
			if (EffectRuntime)
			{
				EffectRuntime->RecomputeContinuous();
			}
			ResolveActivatedTrap(Uid, Side);
		});
		return true;
	}
	if (TryCounterTrap(Side, Other(Side), FindSpellTrap(Uid)))
	{
		if (FDuelCard* Negated = FindSpellTrap(Uid))
		{
			DestroySpellTrap(*Negated, true);
		}
		Log(FString::Printf(TEXT("%s is negated."), *Name), TEXT("trap"));
		return true;
	}
	if (bWinnerSet)
	{
		return true;
	}
	if (FDuelCard* FieldTrap = FindSpellTrap(Uid))
	{
		RevealActivatedTrap(*FieldTrap, Side);
	}
	if (EffectRuntime)
	{
		EffectRuntime->RecomputeContinuous();
	}
	if (bWinnerSet || !FindSpellTrap(Uid))
	{
		return bWinnerSet;
	}
	ResolveActivatedTrap(Uid, Side);
	return true;
}

void FDuelEngine::ResolveTrap(FDuelCard& Trap)
{
	const EDuelOwner Side = Trap.Controller;
	const EDuelOwner Opp = Other(Side);
	const FString Name = Trap.Data.Name;
	const FDuelCard Source = Trap;
	const int32 TrapUid = Trap.Uid;

	// Spiritual Art cost: Tribute 1 monster of the given Attribute the
	// controller chooses, then run the effect.
	auto TributeAttribute = [this, Side, Source](const TCHAR* Attribute, const FString& ArtName,
		TFunction<void(int32 OriginalAtk)> Then)
	{
		TArray<int32> Uids;
		for (const FDuelCard& Monster : SideRef(Side).Monsters)
		{
			if (Monster.IsValid() && Monster.HasAttribute(Attribute)) Uids.Add(Monster.Uid);
		}
		const FString AttributeText = Attribute;
		const FDuelCard* Best = ChooseMonster(Side, [AttributeText](const FDuelCard& C) { return C.HasAttribute(AttributeText); },
			ArtName == TEXT("Spiritual Fire Art - Kurenai"));
		ChooseCardsFor(Side, Source, FString::Printf(TEXT("Choose a %s monster to Tribute for %s."), Attribute, *ArtName),
			Uids, 1, { Best ? Best->Uid : 0 }, [this, AttributeText, ArtName, Then](const TArray<int32>& Picked)
			{
				FDuelCard* Target = Picked.Num() > 0 ? FindMonster(Picked[0]) : nullptr;
				if (!Target)
				{
					return;
				}
				const int32 OriginalAtk = Target->Data.Atk;
				FDuelCard Copy;
				if (RemoveFromZone(Copy, Target->Uid))
				{
					CleanupEquips(Copy);
					MoveToGrave(Copy, TEXT("tribute"), true);
					Log(FString::Printf(TEXT("%s tributes a %s monster."), *ArtName, *AttributeText), TEXT("trap"));
					if (Then && !bWinnerSet)
					{
						Then(OriginalAtk);
					}
				}
			});
	};

	if (Name == TEXT("Call of the Haunted"))
	{
		TArray<int32> Uids;
		int32 BestUid = 0;
		int32 BestAtk = TNumericLimits<int32>::Lowest();
		for (const FDuelCard& GraveCard : SideRef(Side).Graveyard)
		{
			if (GraveCard.IsMonster() && CanBeSpecialSummonedByEffect(GraveCard))
			{
				Uids.Add(GraveCard.Uid);
				if (GraveCard.Data.Atk > BestAtk)
				{
					BestAtk = GraveCard.Data.Atk;
					BestUid = GraveCard.Uid;
				}
			}
		}
		ChooseCardsFor(Side, Source, TEXT("Choose a monster in your Graveyard to Special Summon with Call of the Haunted."),
			Uids, 1, { BestUid }, [this, TrapUid, Side](const TArray<int32>& Picked)
			{
				if (Picked.Num() > 0)
				{
					ReviveFromGraveyard(TrapUid, Side, Picked[0], TEXT("Call of the Haunted"), true);
				}
			});
	}
	else if (Name == TEXT("Backfire"))
	{
		Log(TEXT("Backfire is now active."), TEXT("trap"));
	}
	else if (Name == TEXT("Spiritual Fire Art - Kurenai"))
	{
		TributeAttribute(TEXT("FIRE"), Name, [this, Opp](int32 OriginalAtk)
		{
			InflictDamage(Opp, OriginalAtk, TEXT("Spiritual Fire Art - Kurenai"));
		});
	}
	else if (Name == TEXT("Spiritual Water Art - Aoi"))
	{
		TributeAttribute(TEXT("WATER"), Name, [this, Side, Opp, Source](int32)
		{
			const FDuelSide& OppState = SideRef(Opp);
			if (OppState.Hand.Num() == 0)
			{
				return;
			}
			// The opponent's hand is revealed; the Trap's controller picks the
			// discard (the AI keeps its highest-value pick).
			TArray<int32> Uids;
			int32 BestUid = 0;
			int32 BestValue = TNumericLimits<int32>::Lowest();
			for (const FDuelCard& HandCard : OppState.Hand)
			{
				Uids.Add(HandCard.Uid);
				const int32 Value = AiCardValue(HandCard);
				if (Value > BestValue)
				{
					BestValue = Value;
					BestUid = HandCard.Uid;
				}
			}
			ChooseCardsFor(Side, Source, TEXT("Choose a card in your opponent's hand to discard."), Uids, 1, { BestUid },
				[this, Opp](const TArray<int32>& Picked)
				{
					FDuelSide& OppHand = SideRef(Opp);
					const int32 Index = Picked.Num() > 0
						? OppHand.Hand.IndexOfByPredicate([&Picked](const FDuelCard& C) { return C.Uid == Picked[0]; })
						: INDEX_NONE;
					if (Index == INDEX_NONE)
					{
						return;
					}
					FDuelCard Discarded = OppHand.Hand[Index];
					OppHand.Hand.RemoveAt(Index);
					EmitVisual(EDuelVisualEventType::Discard, Opp, &Discarded, 0, TEXT("SPIRITUAL WATER ART"));
					MoveToGrave(Discarded, TEXT("discard"), false);
					Log(FString::Printf(TEXT("%s %s."), *SideDoes(OppHand.Owner, TEXT("discard")), *CardName(Discarded)), TEXT("trap"));
				});
		});
	}
	else if (Name == TEXT("Spiritual Wind Art - Miyabi"))
	{
		TributeAttribute(TEXT("WIND"), Name, [this, Side, Opp, Source](int32)
		{
			TArray<int32> Uids;
			for (const FDuelCard& Monster : SideRef(Opp).Monsters)
			{
				if (Monster.IsValid()) Uids.Add(Monster.Uid);
			}
			for (const FDuelCard& EnemySpell : SideRef(Opp).Spells)
			{
				if (EnemySpell.IsValid()) Uids.Add(EnemySpell.Uid);
			}
			if (SideRef(Opp).Field.IsValid()) Uids.Add(SideRef(Opp).Field.Uid);
			// Legacy pick: the strongest monster, otherwise the first Spell/Trap.
			int32 DefaultUid = 0;
			if (const FDuelCard* EnemyMonster = ChooseMonster(Opp, [](const FDuelCard&) { return true; }, true))
			{
				DefaultUid = EnemyMonster->Uid;
			}
			else
			{
				for (const FDuelCard& EnemySpell : SideRef(Opp).Spells)
				{
					if (EnemySpell.IsValid()) { DefaultUid = EnemySpell.Uid; break; }
				}
				if (DefaultUid == 0 && SideRef(Opp).Field.IsValid()) DefaultUid = SideRef(Opp).Field.Uid;
			}
			ChooseCardsFor(Side, Source, TEXT("Choose a card your opponent controls to return to the Deck."), Uids, 1,
				{ DefaultUid }, [this](const TArray<int32>& Picked)
				{
					const int32 EnemyUid = Picked.Num() > 0 ? Picked[0] : 0;
					FDuelCard EnemyCopy;
					if (EnemyUid == 0 || !RemoveFromZone(EnemyCopy, EnemyUid))
					{
						return;
					}
					Log(FString::Printf(TEXT("Spiritual Wind Art - Miyabi returns %s to the Deck."), *PublicCardName(EnemyCopy)), TEXT("trap"));
					if (EnemyCopy.IsMonster())
					{
						CleanupEquips(EnemyCopy);
					}
					else
					{
						const FString LinkedName = EnemyCopy.Data.Name;
						const int32 LinkedUid = EnemyCopy.EquippedToUid != 0
							? EnemyCopy.EquippedToUid : EnemyCopy.TiedToUid;
						if (LinkedName == TEXT("Snatch Steal") && LinkedUid != 0)
						{
							if (FDuelCard* Linked = FindMonster(LinkedUid)) ReturnControl(*Linked);
						}
						else if ((LinkedName == TEXT("Premature Burial") || LinkedName == TEXT("Call of the Haunted")
							|| LinkedName == TEXT("Autonomous Action Unit")) && LinkedUid != 0)
						{
							if (FDuelCard* Linked = FindMonster(LinkedUid))
							{
								DestroyMonster(*Linked, false, nullptr, false, LinkedName);
							}
						}
					}
					MoveToDeckBottom(EnemyCopy);
				});
		});
	}
}

bool FDuelEngine::TryCounterSpell(EDuelOwner Caster, EDuelOwner Defender, const FDuelCard* Activated)
{
	return TryCounterCard(Defender, Activated);
}

bool FDuelEngine::TryCounterTrap(EDuelOwner Caster, EDuelOwner Defender, const FDuelCard* Activated)
{
	return TryCounterCard(Defender, Activated);
}

TArray<int32> FDuelEngine::ThunderGiantTargets(const FDuelCard& Giant) const
{
	// "1 face-up monster whose original ATK is lower than this card's ATK", best target first.
	TArray<const FDuelCard*> Targets;
	const int32 Limit = GetAtk(Giant);
	for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
	{
		for (const FDuelCard& Monster : SideRef(Owner).Monsters)
		{
			if (Monster.IsValid() && Monster.bFaceUp && Monster.Uid != Giant.Uid && Monster.Data.Atk < Limit) Targets.Add(&Monster);
		}
	}
	const EDuelOwner Side = Giant.Controller;
	Targets.Sort([this, Side](const FDuelCard& A, const FDuelCard& B)
	{
		if ((A.Controller == Side) != (B.Controller == Side)) return B.Controller == Side;
		return AiFieldValue(A, Side) > AiFieldValue(B, Side);
	});
	TArray<int32> Uids;
	for (const FDuelCard* Target : Targets) Uids.Add(Target->Uid);
	return Uids;
}

TArray<FDuelActionInfo> FDuelEngine::GetMonsterEffectActionsFor(const FDuelCard& Card)
{
	TArray<FDuelActionInfo> Actions;
	if (bWinnerSet || !IsMainPhase() || Card.Controller != ActiveSide || !Card.bFaceUp)
	{
		return Actions;
	}
	const EDuelOwner Side = Card.Controller;
	const EDuelOwner Opp = Other(Side);

	if (IsName(Card, TEXT("Elemental Hero Thunder Giant")))
	{
		if (Card.EffectUsedTurn == TurnNumber)
		{
			return Actions;
		}
		if (ThunderGiantTargets(Card).Num() > 0 && SideRef(Side).Hand.Num() > 0)
		{
			Actions.Add({ EDuelAction::ActivateEffect, TEXT("Discard 1: destroy a monster"), 0 });
		}
	}
	else if (IsName(Card, TEXT("Legendary Flame Lord")))
	{
		if (Card.Counters >= 3)
		{
			Actions.Add({ EDuelAction::ActivateEffect, TEXT("Remove 3 counters: destroy monsters"), 0 });
		}
	}
	else if (IsName(Card, TEXT("Gray Wing")))
	{
		if (Phase == EDuelPhase::Main1 && Card.EffectUsedTurn != TurnNumber && SideRef(Side).Hand.Num() > 0)
		{
			Actions.Add({ EDuelAction::ActivateEffect, TEXT("Discard 1: attack twice"), 0 });
		}
	}
	else if (IsName(Card, TEXT("Lady Ninja Yae")))
	{
		bool bOpponentHasBackrow = SideRef(Opp).Field.IsValid();
		if (!bOpponentHasBackrow)
		{
			for (const FDuelCard& Spell : SideRef(Opp).Spells)
			{
				if (Spell.IsValid()) { bOpponentHasBackrow = true; break; }
			}
		}
		if (bOpponentHasBackrow)
		{
			for (const FDuelCard& HandCard : SideRef(Side).Hand)
			{
				if (HandCard.IsMonster() && HandCard.HasAttribute(TEXT("WIND")))
				{
					Actions.Add({ EDuelAction::ActivateEffect, TEXT("Discard WIND: bounce Spells/Traps"), 0 });
					break;
				}
			}
		}
	}
	else if (IsName(Card, TEXT("Levia-Dragon - Daedalus")))
	{
		if (HasField(Side, TEXT("Umi")) || HasField(Side, TEXT("A Legendary Ocean")))
		{
			Actions.Add({ EDuelAction::ActivateEffect, TEXT("Send Umi: destroy all other cards"), 0 });
		}
	}
	else if (IsName(Card, TEXT("Ocean Dragon Lord - Neo-Daedalus")))
	{
		if (HasField(Side, TEXT("Umi")) || HasField(Side, TEXT("A Legendary Ocean")))
		{
			Actions.Add({ EDuelAction::ActivateEffect, TEXT("Send Umi: wipe the field"), 0 });
		}
	}
	else if (IsName(Card, TEXT("Ultimate Baseball Kid")))
	{
		for (const FDuelCard& Own : SideRef(Side).Monsters)
		{
			if (Own.IsValid() && !IsTributeLocked() && Own.Uid != Card.Uid && Own.HasAttribute(TEXT("FIRE")))
			{
				Actions.Add({ EDuelAction::ActivateEffect, TEXT("Tribute FIRE: 500 damage"), 0 });
				break;
			}
		}
	}
	if (EffectRuntime)
	{
		const TArray<FDuelActionInfo> RuntimeActions = EffectRuntime->GetManualActions(Card);
		Actions.Append(RuntimeActions);
	}
	return Actions;
}

bool FDuelEngine::CanActivateMonsterEffect(const FDuelCard& Card)
{
	return GetMonsterEffectActionsFor(Card).Num() > 0;
}

bool FDuelEngine::ActivateMonsterEffect(int32 Uid, FString& OutError)
{
	if (bWinnerSet)
	{
		OutError = TEXT("The duel is over.");
		return false;
	}
	if (HasPendingChoice())
	{
		OutError = TEXT("Answer the pending choice first.");
		return false;
	}
	const FDuelCard* Origin = FindCard(Uid);
	if (!Origin || Origin->Controller != ActiveSide)
	{
		OutError = TEXT("That card is not yours to use.");
		return false;
	}
	if (EffectRuntime && Origin->IsMonster() && EffectRuntime->IsMonsterEffectLocked())
	{
		OutError = TEXT("Monster effects are currently locked.");
		return false;
	}
	if (EffectRuntime && EffectRuntime->HasManualEffect(*Origin))
	{
		const TArray<int32> Available = EffectRuntime->GetAvailableManualScripts(*Origin);
		if (Available.Num() > 0)
		{
			TArray<FString> Labels;
			int32 Best = 0;
			int32 BestScore = TNumericLimits<int32>::Lowest();
			for (int32 I = 0; I < Available.Num(); ++I)
			{
				Labels.Add(EffectRuntime->GetScriptLabel(Origin->Data.Id, Available[I]));
				const int32 Score = EffectRuntime->EstimateManualScript(*Origin, Available[I]);
				if (Score > BestScore)
				{
					BestScore = Score;
					Best = I;
				}
			}
			if (Available.Num() == 1 || ActiveSide != EDuelOwner::Player)
			{
				const bool bActivated = EffectRuntime->ActivateManualScript(Uid, Available[Best], OutError);
				if (bActivated) OfferOwnTurnResponses();
				return bActivated;
			}
			RequestOption(ActiveSide, *Origin, FString::Printf(TEXT("Which effect of %s?"), *CardName(*Origin)), Labels, Best,
				[this, Uid, Available](int32 Index)
				{
					FString Ignored;
					if (EffectRuntime->ActivateManualScript(Uid, Available[Index], Ignored)) OfferOwnTurnResponses();
				});
			return true;
		}
	}
	FDuelCard* Card = FindMonster(Uid);
	if (!Card)
	{
		OutError = TEXT("That effect cannot be activated right now.");
		return false;
	}
	if (GetMonsterEffectActionsFor(*Card).Num() == 0)
	{
		OutError = TEXT("That effect cannot be activated right now.");
		return false;
	}
	if (bEnforceActivationTiming)
	{
		FString Reason;
		if (!IsActivationLegal(*Card, GetCurrentTimingWindow(), &Reason))
		{
			OutError = Reason.IsEmpty() ? TEXT("That monster effect cannot be activated in this timing window.") : Reason;
			return false;
		}
	}
	const EDuelOwner Side = Card->Controller;
	const EDuelOwner Opp = Other(Side);
	const FString Name = CardName(*Card);
	const int32 CardUid = Card->Uid;
	const int32 CurrentAtk = GetAtk(*Card);

	auto MarkUsed = [this, CardUid]()
	{
		if (FDuelCard* Still = FindMonster(CardUid))
		{
			Still->EffectUsedTurn = TurnNumber;
		}
	};
	const FDuelCard SourceCopy = *Card;
	if (!bMonsterEffectUncontested && OfferMonsterNegation(SourceCopy, [this, CardUid](bool bNegated)
		{
			if (bNegated || bWinnerSet) return;
			FString Ignored;
			bMonsterEffectUncontested = true;
			ActivateMonsterEffect(CardUid, Ignored);
			bMonsterEffectUncontested = false;
		}))
	{
		return true;
	}
	if (Name == TEXT("Elemental Hero Thunder Giant"))
	{
		// Used up when it is activated, so an open question cannot be skipped to use it twice.
		MarkUsed();
		TArray<int32> Targets = ThunderGiantTargets(SourceCopy);
		ChooseCardsFor(Side, SourceCopy, TEXT("Choose a monster to destroy with Elemental Hero Thunder Giant."), Targets, 1,
			Targets, [this, Side, SourceCopy](const TArray<int32>& Picked)
			{
				const int32 TargetUid = Picked.Num() > 0 ? Picked[0] : 0;
				DiscardChosen(Side, SourceCopy, 1, TEXT("Thunder Giant"), [this, Side, TargetUid]()
				{
					if (FDuelCard* Target = FindMonster(TargetUid))
					{
						Log(FString::Printf(TEXT("Elemental Hero Thunder Giant destroys %s."), *CardName(*Target)), TEXT("effect"));
						EmitVisual(EDuelVisualEventType::Effect, Side, nullptr, 0, TEXT("Thunder Giant"));
						DestroyMonster(*Target, false, nullptr, false, TEXT("Thunder Giant"));
						CheckWinner();
					}
				});
			});
	}
	else if (Name == TEXT("Legendary Flame Lord"))
	{
		if (Card->Counters >= 3)
		{
			Card->Counters -= 3;
			TArray<int32> MonsterUids;
			for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
			{
				for (const FDuelCard& Monster : SideRef(Owner).Monsters)
				{
					if (Monster.IsValid() && Monster.Uid != CardUid) MonsterUids.Add(Monster.Uid);
				}
			}
			Log(TEXT("Legendary Flame Lord removes 3 Spell Counters and destroys all other monsters."), TEXT("effect"));
			EmitVisual(EDuelVisualEventType::Effect, Side, nullptr, 0, TEXT("SPELL COUNTERS"));
			for (int32 MonsterUid : MonsterUids)
			{
				if (FDuelCard* Monster = FindMonster(MonsterUid))
				{
					DestroyMonster(*Monster, false, nullptr, false, TEXT("Legendary Flame Lord"));
				}
			}
		}
	}
	else if (Name == TEXT("Gray Wing"))
	{
		MarkUsed();
		DiscardChosen(Side, SourceCopy, 1, TEXT("Gray Wing"), [this, Side, CardUid]()
		{
			if (FDuelCard* Still = FindMonster(CardUid))
			{
				Still->ExtraAttacks = 1;
				Still->bHasAttacked = false;
			}
			Log(TEXT("Gray Wing can attack twice this Battle Phase."), TEXT("effect"));
			EmitVisual(EDuelVisualEventType::Effect, Side, nullptr, 0, TEXT("GRAY WING: DOUBLE ATTACK"));
		});
	}
	else if (Name == TEXT("Lady Ninja Yae"))
	{
		TArray<const FDuelCard*> Winds;
		for (const FDuelCard& HandCard : SideRef(Side).Hand)
		{
			if (HandCard.IsMonster() && HandCard.HasAttribute(TEXT("WIND"))) Winds.Add(&HandCard);
		}
		Winds.Sort([this](const FDuelCard& A, const FDuelCard& B) { return AiCardValue(A) < AiCardValue(B); });
		TArray<int32> WindUids;
		for (const FDuelCard* Wind : Winds) WindUids.Add(Wind->Uid);
		ChooseCardsFor(Side, SourceCopy, TEXT("Choose a WIND monster to discard for Lady Ninja Yae."), WindUids, 1, WindUids,
			[this, Side, Opp](const TArray<int32>& Picked)
			{
				FDuelCard Discarded;
				if (Picked.Num() == 0 || !RemoveFromZone(Discarded, Picked[0]))
				{
					return;
				}
				EmitVisual(EDuelVisualEventType::Discard, Side, &Discarded, 0, TEXT("LADY NINJA YAE"));
				{
					TGuardValue<bool> Cost(bDiscardIsCost, true);
					MoveToGrave(Discarded, TEXT("discard"), false);
				}
				TArray<int32> SpellUids;
				for (const FDuelCard& Spell : SideRef(Opp).Spells)
				{
					if (Spell.IsValid()) SpellUids.Add(Spell.Uid);
				}
				if (SideRef(Opp).Field.IsValid()) SpellUids.Add(SideRef(Opp).Field.Uid);
				for (int32 SpellUid : SpellUids)
				{
					if (FDuelCard* Spell = FindSpellTrap(SpellUid)) ReturnSpellTrapToHand(*Spell);
				}
				Log(FString::Printf(TEXT("Lady Ninja Yae discards %s and returns the opponent's Spell/Trap Cards to the hand."),
					*CardName(Discarded)), TEXT("effect"));
				EmitVisual(EDuelVisualEventType::Effect, Side, nullptr, 0, TEXT("LADY NINJA YAE"));
			});
	}
	else if (Name == TEXT("Levia-Dragon - Daedalus") || Name == TEXT("Ocean Dragon Lord - Neo-Daedalus"))
	{
		if (HasField(Side, TEXT("Umi")) || HasField(Side, TEXT("A Legendary Ocean")))
		{
			if (FDuelCard* FieldCard = FindSpellTrap(SideRef(Side).Field.Uid))
			{
				FDuelCard FieldCopy;
				const int32 FieldUid = FieldCard->Uid;
				const FString FieldName = FieldCard->Data.Name;
				if (RemoveFromZone(FieldCopy, FieldUid))
				{
					MoveToGrave(FieldCopy, TEXT("field spell replaced"), true);
					Log(FString::Printf(TEXT("%s sends %s to the Graveyard."), *Name, *FieldName), TEXT("effect"));
				}
			}
			TArray<int32> MonsterUids;
			for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
			{
				for (const FDuelCard& Monster : SideRef(Owner).Monsters)
				{
					if (Monster.IsValid() && Monster.Uid != CardUid) MonsterUids.Add(Monster.Uid);
				}
			}
			if (Name == TEXT("Levia-Dragon - Daedalus"))
			{
				BeginDestroyGroup();
				for (int32 MonsterUid : MonsterUids)
				{
					if (FDuelCard* Monster = FindMonster(MonsterUid)) DestroyMonster(*Monster, false, nullptr, false, Name);
				}
				EndDestroyGroup();
				DestroyAllSpellTraps(true);
				Log(TEXT("Levia-Dragon - Daedalus destroys all other cards."), TEXT("effect"));
			}
			else
			{
				// "Send" is not "destroy": no protection helps and nothing that waits for a destruction answers.
				TArray<int32> FieldUids = MonsterUids;
				for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
				{
					for (const FDuelCard& Spell : SideRef(Owner).Spells) if (Spell.IsValid()) FieldUids.Add(Spell.Uid);
					if (SideRef(Owner).Field.IsValid()) FieldUids.Add(SideRef(Owner).Field.Uid);
				}
				for (int32 FieldUid : FieldUids)
				{
					FDuelCard Sent;
					if (bWinnerSet || !(FindMonster(FieldUid) || FindSpellTrap(FieldUid)) || !RemoveFromZone(Sent, FieldUid)) continue;
					if (Sent.IsMonster()) CleanupEquips(Sent);
					MoveToGrave(Sent, Name, true);
				}
				for (EDuelOwner Owner : { EDuelOwner::Player, EDuelOwner::Opponent })
				{
					TArray<FDuelCard> HandCopy = SideRef(Owner).Hand;
					SideRef(Owner).Hand.Reset();
					for (const FDuelCard& HandCard : HandCopy)
					{
						EmitVisual(EDuelVisualEventType::Discard, Owner, &HandCard, 0, TEXT("NEO-DAEDALUS"));
						MoveToGrave(HandCard, TEXT("discard"), false);
					}
				}
				Log(TEXT("Ocean Dragon Lord - Neo-Daedalus sends every other card in play to the Graveyard."), TEXT("effect"));
			}
		}
	}
	else if (Name == TEXT("Ultimate Baseball Kid"))
	{
		TArray<const FDuelCard*> Fires;
		for (const FDuelCard& Own : SideRef(Side).Monsters)
		{
			if (Own.IsValid() && !IsTributeLocked() && Own.Uid != CardUid && Own.HasAttribute(TEXT("FIRE"))) Fires.Add(&Own);
		}
		Fires.Sort([this, Side](const FDuelCard& A, const FDuelCard& B) { return AiFieldValue(A, Side) < AiFieldValue(B, Side); });
		TArray<int32> FireUids;
		for (const FDuelCard* Fire : Fires) FireUids.Add(Fire->Uid);
		ChooseCardsFor(Side, SourceCopy, TEXT("Choose a FIRE monster to Tribute for Ultimate Baseball Kid."), FireUids, 1, FireUids,
			[this, Opp](const TArray<int32>& Picked)
			{
				FDuelCard Copy;
				if (Picked.Num() == 0 || !RemoveFromZone(Copy, Picked[0]))
				{
					return;
				}
				CleanupEquips(Copy);
				MoveToGrave(Copy, TEXT("tribute"), true);
				Log(FString::Printf(TEXT("%s is tributed for Ultimate Baseball Kid."), *CardName(Copy)), TEXT("effect"));
				InflictDamage(Opp, 500, TEXT("Ultimate Baseball Kid"));
				CheckWinner();
			});
	}
	CheckWinner();
	return true;
}

void FDuelEngine::DebugFinishDuel(bool bPlayerWins)
{
	if (!bWinnerSet)
	{
		if (bPlayerWins) Opponent.LP = 0;
		else Player.LP = 0;
		EndDuel(bPlayerWins ? EDuelOwner::Player : EDuelOwner::Opponent,
			bPlayerWins
				? FString::Printf(TEXT("%s's Life Points reached 0."), *OpponentDisplayName)
				: FString(TEXT("Your Life Points reached 0.")));
	}
}

// ---------------------------------------------------------------------------
// Rules architecture: choices, chain, timing, deck validation, scenario/ante
// ---------------------------------------------------------------------------

namespace
{
	bool IsResponseTimingWindow(EDuelTimingWindow Window)
	{
		return Window == EDuelTimingWindow::ResponseToActivation
			|| Window == EDuelTimingWindow::ResponseToTrap
			|| Window == EDuelTimingWindow::ResponseToSummon
			|| Window == EDuelTimingWindow::ResponseToAttack;
	}

	bool IsMainTimingWindow(EDuelTimingWindow Window)
	{
		return Window == EDuelTimingWindow::Main1 || Window == EDuelTimingWindow::Main2;
	}

	bool IsWindowInList(const TArray<EDuelTimingWindow>& Windows, EDuelTimingWindow Window)
	{
		return Windows.Contains(Window) || Windows.Contains(EDuelTimingWindow::Any);
	}
}

// ---------------------------------------------------------------------------
// Choices / targeting
// ---------------------------------------------------------------------------

bool FDuelEngine::HasPendingChoiceFor(EDuelOwner Side) const
{
	for (const FDuelChoiceRequest& Request : PendingChoices)
	{
		if (Request.Side == Side)
		{
			return true;
		}
	}
	return false;
}

const FDuelChoiceRequest* FDuelEngine::GetPendingChoice() const
{
	return PendingChoices.Num() > 0 ? &PendingChoices[0] : nullptr;
}

int32 FDuelEngine::RequestChoice(const FDuelChoiceRequest& Request,
	TFunction<void(const FDuelChoiceRequest&, const TArray<int32>&)> OnResolved)
{
	if (bWinnerSet)
	{
		Log(TEXT("A choice was requested after the duel ended."), TEXT("error"));
		return 0;
	}
	FDuelChoiceRequest Stored = Request;
	if (Stored.Options.Num() == 0)
	{
		Log(TEXT("A choice request had no options and was ignored."), TEXT("error"));
		return 0;
	}
	if (Stored.RequestId <= 0
		|| PendingChoices.ContainsByPredicate([&Stored](const FDuelChoiceRequest& Existing)
		{
			return Existing.RequestId == Stored.RequestId;
		})
		|| ChoiceResolvers.Contains(Stored.RequestId))
	{
		Stored.RequestId = NextChoiceRequestId++;
	}
	else
	{
		NextChoiceRequestId = FMath::Max(NextChoiceRequestId, Stored.RequestId + 1);
	}
	if (Stored.MinSelections < 0)
	{
		Stored.MinSelections = 0;
	}
	Stored.MinSelections = FMath::Min(Stored.MinSelections, Stored.Options.Num());
	if (Stored.MaxSelections <= 0)
	{
		Stored.MaxSelections = 1;
	}
	if (Stored.MaxSelections < Stored.MinSelections)
	{
		Stored.MaxSelections = Stored.MinSelections;
	}
	Stored.MaxSelections = FMath::Min(Stored.MaxSelections, Stored.Options.Num());

	const int32 RequestId = Stored.RequestId;
	if (OnResolved)
	{
		ChoiceResolvers.Add(RequestId, MoveTemp(OnResolved));
	}
	const bool bAutoAnswer = bAutoAnswerAllChoices
		|| (bAutoAnswerAiChoices && Stored.Side == EDuelOwner::Opponent);
	if (bAutoAnswer)
	{
		TArray<int32> OptionIds;
		BuildAutoChoiceAnswer(Stored, OptionIds);
		Log(FString::Printf(TEXT("AI answers: %s"), *Stored.Prompt), TEXT("debug"));
		InvokeChoiceResolver(RequestId, Stored, OptionIds);
		// Auto-answered requests bypass AnswerChoice(), so run the same
		// post-choice cleanup that a manual answer would trigger.
		FlushPendingActivationCleanup();
		return RequestId;
	}

	PendingChoices.Add(Stored);
	Log(FString::Printf(TEXT("Choice pending: %s"), *Stored.Prompt), TEXT("debug"));
	return RequestId;
}

bool FDuelEngine::BuildAutoChoiceAnswer(const FDuelChoiceRequest& Request, TArray<int32>& OutOptionIds) const
{
	OutOptionIds.Reset();
	TSet<int32> Chosen;

	auto AddIfLegal = [&Request, &OutOptionIds, &Chosen](int32 OptionId) -> bool
	{
		if (OutOptionIds.Num() >= Request.MaxSelections)
		{
			return false;
		}
		const FDuelChoiceOption* Option = Request.Options.FindByPredicate([OptionId](const FDuelChoiceOption& Candidate)
		{
			return Candidate.Id == OptionId;
		});
		if (!Option || !Option->bEnabled || Chosen.Contains(OptionId))
		{
			return false;
		}
		Chosen.Add(OptionId);
		OutOptionIds.Add(OptionId);
		return true;
	};

	for (int32 OptionId : Request.DefaultOptionIds)
	{
		AddIfLegal(OptionId);
	}
	if (OutOptionIds.Num() < Request.MinSelections)
	{
		for (const FDuelChoiceOption& Option : Request.Options)
		{
			if (OutOptionIds.Num() >= Request.MinSelections)
			{
				break;
			}
			AddIfLegal(Option.Id);
		}
	}
	return OutOptionIds.Num() >= Request.MinSelections;
}

bool FDuelEngine::IsChoiceAnswerValid(const FDuelChoiceRequest& Request, const TArray<int32>& OptionIds, FString& OutError) const
{
	if (OptionIds.Num() < Request.MinSelections)
	{
		OutError = FString::Printf(TEXT("At least %d option(s) must be selected."), Request.MinSelections);
		return false;
	}
	if (OptionIds.Num() > Request.MaxSelections)
	{
		OutError = FString::Printf(TEXT("At most %d option(s) may be selected."), Request.MaxSelections);
		return false;
	}
	TSet<int32> Seen;
	for (int32 OptionId : OptionIds)
	{
		const FDuelChoiceOption* Option = Request.Options.FindByPredicate([OptionId](const FDuelChoiceOption& Candidate)
		{
			return Candidate.Id == OptionId;
		});
		if (!Option)
		{
			OutError = FString::Printf(TEXT("Option %d is not part of this choice."), OptionId);
			return false;
		}
		if (!Option->bEnabled)
		{
			OutError = Option->DisabledReason.IsEmpty()
				? FString::Printf(TEXT("Option %d is not legal."), OptionId)
				: Option->DisabledReason;
			return false;
		}
		if (Seen.Contains(OptionId))
		{
			OutError = FString::Printf(TEXT("Option %d was selected twice."), OptionId);
			return false;
		}
		Seen.Add(OptionId);
	}
	return true;
}

void FDuelEngine::InvokeChoiceResolver(int32 RequestId, const FDuelChoiceRequest& Request, const TArray<int32>& OptionIds)
{
	TFunction<void(const FDuelChoiceRequest&, const TArray<int32>&)> Resolver;
	if (TFunction<void(const FDuelChoiceRequest&, const TArray<int32>&)>* Found = ChoiceResolvers.Find(RequestId))
	{
		Resolver = MoveTemp(*Found);
		ChoiceResolvers.Remove(RequestId);
	}
	if (Resolver)
	{
		Resolver(Request, OptionIds);
	}
}

void FDuelEngine::FlushPendingActivationCleanup()
{
	// A one-shot Spell/Trap should stay on the field while its target choice is
	// being answered; moving it to the Graveyard first made the effect look
	// already resolved and broke scripts that need the source on the field.
	if (HasPendingChoice() || PendingActivationCleanupUids.Num() == 0)
	{
		return;
	}

	// Work from a copy: destroying a card can trigger an effect that queues a
	// new choice, in which case the remaining cards must stay deferred.
	const TArray<int32> Pending = PendingActivationCleanupUids.Array();
	PendingActivationCleanupUids.Reset();
	for (int32 Uid : Pending)
	{
		if (HasPendingChoice())
		{
			PendingActivationCleanupUids.Add(Uid);
			continue;
		}

		FDuelCard* Card = FindSpellTrap(Uid);
		if (!Card || IsPersistentSpellTrap(*Card))
		{
			continue;
		}
		if (Card->IsTrap())
		{
			SendResolvedTrap(Uid);
		}
		else
		{
			FDuelCard Copy;
			if (RemoveFromZone(Copy, Uid))
			{
				MoveToGrave(Copy, TEXT("resolve"), true);
			}
		}
	}
}

void FDuelEngine::ContinueAfterPlayerChoices(TFunction<void()> Fn)
{
	if (!Fn || bWinnerSet)
	{
		return;
	}
	if (!HasPendingChoiceFor(EDuelOwner::Player) && DeferredContinuations.Num() == 0)
	{
		Fn();
		return;
	}
	DeferredContinuations.Add(MoveTemp(Fn));
}

void FDuelEngine::RunDeferredContinuations()
{
	if (bRunningContinuations)
	{
		return;
	}
	bRunningContinuations = true;
	while (!bWinnerSet && DeferredContinuations.Num() > 0 && !HasPendingChoiceFor(EDuelOwner::Player))
	{
		TFunction<void()> Next = MoveTemp(DeferredContinuations[0]);
		DeferredContinuations.RemoveAt(0);
		if (Next)
		{
			Next();
		}
	}
	bRunningContinuations = false;
	if (bWinnerSet)
	{
		DeferredContinuations.Reset();
	}
}

bool FDuelEngine::AnswerChoice(int32 RequestId, const TArray<int32>& InOptionIds, FString& OutError)
{
	// Copy the answer first: a caller may pass an array that lives inside the
	// queued request (for example its DefaultOptionIds), which is destroyed
	// when the request leaves the queue below.
	const TArray<int32> OptionIds = InOptionIds;
	if (PendingChoices.Num() == 0)
	{
		OutError = TEXT("There is no pending choice.");
		return false;
	}
	if (PendingChoices[0].RequestId != RequestId)
	{
		OutError = TEXT("That is not the active choice.");
		return false;
	}

	const FDuelChoiceRequest Request = PendingChoices[0];
	if (!IsChoiceAnswerValid(Request, OptionIds, OutError))
	{
		return false;
	}

	PendingChoices.RemoveAt(0);
	FString Labels;
	for (int32 OptionId : OptionIds)
	{
		for (const FDuelChoiceOption& Option : Request.Options)
		{
			if (Option.Id == OptionId && !Option.Label.IsEmpty())
			{
				Labels += Labels.IsEmpty() ? Option.Label : FString::Printf(TEXT(", %s"), *Option.Label);
				break;
			}
		}
	}
	Log(FString::Printf(TEXT("Choice answered: %s%s"), *Request.Prompt,
		Labels.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" -> %s"), *Labels)), TEXT("debug"));
	InvokeChoiceResolver(Request.RequestId, Request, OptionIds);

	// If the player's answer uncovered an opponent-side question, drain it now
	// so the AI cannot stall behind the player queue.
	if (bAutoAnswerAiChoices)
	{
		while (!bWinnerSet)
		{
			const FDuelChoiceRequest* HeadChoice = GetPendingChoice();
			if (!HeadChoice || HeadChoice->Side != EDuelOwner::Opponent)
			{
				break;
			}
			FString AutoError;
			if (!AutoAnswerPendingChoice(&AutoError))
			{
				break;
			}
		}
	}
	FlushPendingActivationCleanup();
	// Work suspended behind this answer (for example the rest of an attack
	// after a response window) continues once no player question is left.
	RunDeferredContinuations();
	DrainOpponentChoices();
	FlushPendingActivationCleanup();
	// The answer may have completed Exodia or emptied somebody's Life Points.
	if (Request.Side == EDuelOwner::Player && !bAutoAnswerAllChoices && !HasPendingChoice()) CheckWinner();
	// A handoff deferred behind a player prompt continues once the queue is
	// clear (D2); the resolver above may have queued follow-up questions.
	ContinueDeferredPlayerHandoff();
	return true;
}

bool FDuelEngine::AutoAnswerPendingChoice(FString* OutError)
{
	if (PendingChoices.Num() == 0)
	{
		if (OutError) *OutError = TEXT("There is no pending choice.");
		return false;
	}
	const FDuelChoiceRequest Request = PendingChoices[0];
	TArray<int32> OptionIds;
	BuildAutoChoiceAnswer(Request, OptionIds);
	FString Error;
	if (!AnswerChoice(Request.RequestId, OptionIds, Error))
	{
		if (OutError) *OutError = Error;
		return false;
	}
	return true;
}

bool FDuelEngine::CancelChoice(int32 RequestId, FString& OutError)
{
	if (PendingChoices.Num() == 0)
	{
		OutError = TEXT("There is no pending choice.");
		return false;
	}
	if (PendingChoices[0].RequestId != RequestId)
	{
		OutError = TEXT("That is not the active choice.");
		return false;
	}
	if (!PendingChoices[0].bCancellable)
	{
		OutError = TEXT("That choice cannot be cancelled.");
		return false;
	}
	const FDuelChoiceRequest Request = PendingChoices[0];
	PendingChoices.RemoveAt(0);
	InvokeChoiceResolver(Request.RequestId, Request, TArray<int32>());
	Log(FString::Printf(TEXT("Choice cancelled: %s"), *Request.Prompt), TEXT("debug"));
	FlushPendingActivationCleanup();
	RunDeferredContinuations();
	DrainOpponentChoices();
	FlushPendingActivationCleanup();
	if (Request.Side == EDuelOwner::Player && !bAutoAnswerAllChoices && !HasPendingChoice()) CheckWinner();
	ContinueDeferredPlayerHandoff();
	return true;
}

void FDuelEngine::ClearPendingChoices()
{
	PendingChoices.Reset();
	ChoiceResolvers.Reset();
	DeferredContinuations.Reset();
	bPlayerEndHandoffDeferred = false;
	FlushPendingActivationCleanup();
}

void FDuelEngine::RequestOption(EDuelOwner Chooser, const FDuelCard& Source, const FString& Prompt, const TArray<FString>& Labels,
	int32 Default, TFunction<void(int32)> OnPicked)
{
	FDuelChoiceRequest Request;
	Request.Type = EDuelChoiceType::Generic;
	Request.Prompt = Prompt;
	Request.Side = Chooser;
	Request.MinSelections = 1;
	Request.MaxSelections = 1;
	Request.SourceCardUid = Source.Uid;
	Request.SourceCardId = Source.Data.Id;
	Request.DefaultOptionIds.Add(Default + 1);
	for (int32 I = 0; I < Labels.Num(); ++I)
	{
		FDuelChoiceOption Option;
		Option.Id = I + 1;
		Option.Label = Labels[I];
		Request.Options.Add(Option);
	}
	if (RequestChoice(Request, [OnPicked, Default](const FDuelChoiceRequest&, const TArray<int32>& OptionIds)
		{
			OnPicked(OptionIds.Num() > 0 ? OptionIds[0] - 1 : Default);
		}) == 0)
	{
		OnPicked(Default);
	}
}

int32 FDuelEngine::RequestOptionalTrigger(const FDuelCard& SourceCard, const FString& Prompt, bool bDefaultYes,
	TFunction<void(bool)> OnResolved)
{
	FDuelChoiceRequest Request;
	Request.Type = EDuelChoiceType::YesNo;
	Request.Prompt = Prompt;
	Request.Side = EDuelOwner::Player;
	Request.MinSelections = 1;
	Request.MaxSelections = 1;
	Request.SourceCardUid = SourceCard.Uid;
	Request.SourceCardId = SourceCard.Data.Id;
	Request.DefaultOptionIds.Add(bDefaultYes ? 1 : 2);

	FDuelChoiceOption Yes;
	Yes.Id = 1;
	Yes.Label = TEXT("Activate");
	Request.Options.Add(Yes);

	FDuelChoiceOption No;
	No.Id = 2;
	No.Label = TEXT("Do not activate");
	Request.Options.Add(No);

	return RequestChoice(Request, [OnResolved](const FDuelChoiceRequest&, const TArray<int32>& OptionIds)
	{
		if (OnResolved)
		{
			OnResolved(OptionIds.Num() > 0 && OptionIds[0] == 1);
		}
	});
}

// ---------------------------------------------------------------------------
// Player response windows
// ---------------------------------------------------------------------------

bool FDuelEngine::IsLegacyAttackTrapName(const FString& Name) const
{
	return Name == TEXT("Mirror Force")
		|| Name == TEXT("Magic Cylinder")
		|| Name == TEXT("Negate Attack")
		|| Name == TEXT("A Hero Emerges");
}

FString FDuelEngine::DescribeChoiceCard(const FDuelCard& Card) const
{
	const bool bYours = Card.Controller == EDuelOwner::Player;
	const TCHAR* Owner = bYours ? TEXT("Your") : TEXT("Opponent's");
	const int32 MonsterZone = FindMonsterZone(Card.Controller, Card.Uid);
	const int32 SpellZone = FindSpellZone(Card.Controller, Card.Uid);
	const FDuelSide& State = SideRef(Card.Controller);
	const auto IsIt = [&Card](const FDuelCard& C) { return C.Uid == Card.Uid; };
	// The opponent's face-down cards stay secret, also while they are being targeted.
	const bool bSecret = !bYours && !Card.bFaceUp;
	if (MonsterZone != INDEX_NONE)
	{
		return bSecret ? FString::Printf(TEXT("%s zone %d: Set monster"), Owner, MonsterZone + 1)
			: FString::Printf(TEXT("%s zone %d: %s (%d/%d)"), Owner, MonsterZone + 1, *CardName(Card), GetAtk(Card), GetDef(Card));
	}
	if (SpellZone != INDEX_NONE)
	{
		return bSecret ? FString::Printf(TEXT("%s Spell/Trap zone %d: Set card"), Owner, SpellZone + 1)
			: FString::Printf(TEXT("%s Spell/Trap: %s"), Owner, *CardName(Card));
	}
	if (State.Field.Uid == Card.Uid)
	{
		return FString::Printf(TEXT("%s Field Spell: %s"), Owner, bSecret ? TEXT("Set card") : *CardName(Card));
	}
	const FString Named = Card.IsMonster() ? FString::Printf(TEXT("%s (%d/%d)"), *CardName(Card), GetAtk(Card), GetDef(Card)) : CardName(Card);
	return State.Graveyard.ContainsByPredicate(IsIt) ? FString::Printf(TEXT("%s Graveyard: %s"), Owner, *Named)
		: State.Banished.ContainsByPredicate(IsIt) ? FString::Printf(TEXT("%s banished: %s"), Owner, *Named)
		: State.Hand.ContainsByPredicate(IsIt) ? FString::Printf(TEXT("%s hand: %s"), Owner, *Named) : Named;
}

FString FDuelEngine::DescribeResponseCard(const FDuelCard& Card) const
{
	const int32 Zone = FindSpellZone(Card.Controller, Card.Uid);
	return Zone != INDEX_NONE
		? FString::Printf(TEXT("Zone %d: %s"), Zone + 1, *CardName(Card))
		: CardName(Card);
}

void FDuelEngine::RevealActivatedTrap(FDuelCard& Trap, EDuelOwner Side)
{
	const int32 TrapUid = Trap.Uid;
	const FString TrapName = CardName(Trap);
	Trap.bFaceUp = true;
	Log(FString::Printf(TEXT("%s %s %s!"), *SideRef(Side).Name,
		Side == EDuelOwner::Player ? TEXT("activate") : TEXT("activates"), *TrapName), TEXT("trap"));
	FDuelVisualEvent& TrapEvent = EmitVisual(EDuelVisualEventType::Trap, Side, &Trap, 0, TrapName);
	TrapEvent.Zone = FindSpellZone(Side, TrapUid);
	if (Side == EDuelOwner::Player)
	{
		++ResultStats.TrapsActivated;
	}
	if (EffectRuntime)
	{
		const FDuelCard Copy = Trap;
		EffectRuntime->OnCardActivated(Side, Copy.IsTrap(), &Copy);
	}
}

bool FDuelEngine::HasActivationRequirements(const FDuelCard& Card) const
{
	const EDuelOwner Side = Card.Controller;
	const FDuelSide& State = SideRef(Side);
	auto ControlsAttribute = [&State](const TCHAR* Attribute)
	{
		return State.Monsters.ContainsByPredicate([Attribute](const FDuelCard& C)
		{
			return C.IsValid() && C.HasAttribute(Attribute);
		});
	};
	if (IsName(Card, TEXT("Call of the Haunted")))
	{
		return EmptyMonsterZone(Side) != INDEX_NONE
			&& State.Graveyard.ContainsByPredicate([this](const FDuelCard& C)
			{
				return C.IsMonster() && CanBeSpecialSummonedByEffect(C);
			});
	}
	if (IsTributeLocked() && Card.Data.Name.StartsWith(TEXT("Spiritual ")) && Card.Data.Name.Contains(TEXT(" Art - ")))
	{
		return false;
	}
	if (IsName(Card, TEXT("Spiritual Fire Art - Kurenai")))
	{
		return ControlsAttribute(TEXT("FIRE"));
	}
	if (IsName(Card, TEXT("Spiritual Water Art - Aoi")))
	{
		return ControlsAttribute(TEXT("WATER")) && SideRef(Other(Side)).Hand.Num() > 0;
	}
	if (IsName(Card, TEXT("Spiritual Wind Art - Miyabi")))
	{
		return ControlsAttribute(TEXT("WIND")) && CountMonsters(Other(Side)) + CountSpells(Other(Side)) > 0;
	}
	if (IsName(Card, TEXT("Book of Moon")))
	{
		for (EDuelOwner CheckSide : { EDuelOwner::Player, EDuelOwner::Opponent })
		{
			if (SideRef(CheckSide).Monsters.ContainsByPredicate([](const FDuelCard& C) { return C.IsValid() && C.bFaceUp; }))
			{
				return true;
			}
		}
		return false;
	}
	if (EffectRuntime && EffectRuntime->HasScript(Card.Data.Id))
	{
		return EffectRuntime->CanActivateScriptNow(Card, true);
	}
	return HasCardEffect(Card);
}

bool FDuelEngine::CanActivateSetCardInWindow(const FDuelCard& Card, EDuelTimingWindow Window) const
{
	if (bWinnerSet || !Card.IsValid() || Card.bFaceUp || IsSetTooRecently(Card))
	{
		return false;
	}
	if (EffectRuntime && EffectRuntime->IsCardActivationLocked(Card))
	{
		return false;
	}
	if (Card.IsSpell())
	{
		if (Card.Data.Subtype != TEXT("Quick-Play"))
		{
			return false;
		}
	}
	else if (Card.IsTrap())
	{
		if (!IsManualTrapCard(Card))
		{
			return false;
		}
	}
	else
	{
		return false;
	}
	if (!IsActivationLegal(Card, Window, nullptr))
	{
		return false;
	}
	return HasActivationRequirements(Card);
}

void FDuelEngine::CollectSetCardResponses(EDuelTimingWindow Window, TArray<FResponseCandidate>& OutCandidates,
	int32 ExcludeUid)
{
	for (const FDuelCard& Card : Player.Spells)
	{
		if (!Card.IsValid() || Card.Uid == ExcludeUid || Card.Controller != EDuelOwner::Player)
		{
			continue;
		}
		const bool bAlreadyListed = OutCandidates.ContainsByPredicate([&Card](const FResponseCandidate& Existing)
		{
			return Existing.CardUid == Card.Uid;
		});
		if (bAlreadyListed || !CanActivateSetCardInWindow(Card, Window))
		{
			continue;
		}
		FResponseCandidate Candidate;
		Candidate.Kind = EResponseKind::SetCard;
		Candidate.CardUid = Card.Uid;
		Candidate.Label = DescribeResponseCard(Card);
		OutCandidates.Add(Candidate);
	}
}

void FDuelEngine::CollectDeferredScriptResponses(TArray<FResponseCandidate>& OutCandidates)
{
	if (!EffectRuntime)
	{
		return;
	}
	for (int32 Index = 0; Index < EffectRuntime->GetDeferredResponseCount(); ++Index)
	{
		if (!EffectRuntime->IsDeferredResponseLegal(Index))
		{
			continue;
		}
		const int32 Uid = EffectRuntime->GetDeferredResponseCardUid(Index);
		const FDuelCard* Card = FindSpellTrap(Uid);
		if (!Card)
		{
			continue;
		}
		const bool bAlreadyListed = OutCandidates.ContainsByPredicate([Uid](const FResponseCandidate& Existing)
		{
			return Existing.CardUid == Uid;
		});
		if (bAlreadyListed)
		{
			continue;
		}
		FResponseCandidate Candidate;
		Candidate.Kind = EResponseKind::DeferredScript;
		Candidate.CardUid = Uid;
		Candidate.DeferredIndex = Index;
		Candidate.Label = DescribeResponseCard(*Card);
		OutCandidates.Add(Candidate);
	}
}

bool FDuelEngine::OpenPlayerResponseWindow(EDuelTimingWindow Window, const FString& Prompt, int32 SourceUid,
	const TArray<FResponseCandidate>& Candidates, TFunction<void(const FResponseCandidate*)> OnAnswer)
{
	if (bWinnerSet || Candidates.Num() == 0)
	{
		return false;
	}
	FDuelChoiceRequest Request;
	Request.Type = EDuelChoiceType::ChainResponse;
	Request.Prompt = Prompt;
	Request.Side = EDuelOwner::Player;
	Request.MinSelections = 1;
	Request.MaxSelections = 1;
	Request.SourceCardUid = SourceUid;
	if (const FDuelCard* Source = FindCard(SourceUid))
	{
		Request.SourceCardId = Source->Data.Id;
	}
	Request.TargetZone = EDuelZone::SpellTrap;
	// Esc / CANCEL simply passes: the duel continues without a response.
	Request.bCancellable = true;
	Request.Context = TEXT("response_window");

	for (int32 Index = 0; Index < Candidates.Num(); ++Index)
	{
		const FResponseCandidate& Candidate = Candidates[Index];
		FDuelChoiceOption Option;
		Option.Id = Index + 1;
		Option.Label = Candidate.Label;
		Option.CardUid = Candidate.CardUid;
		if (const FDuelCard* Card = FindCard(Candidate.CardUid))
		{
			Option.CardId = Card->Data.Id;
			if (Card->IsMonster())
			{
				Option.Zone = EDuelZone::Monster;
				Option.ZoneIndex = FindMonsterZone(Card->Controller, Card->Uid);
			}
			else if (Candidate.Kind == EResponseKind::HandQuickPlay)
			{
				const int32 HandUid = Card->Uid;
				Option.Zone = EDuelZone::Hand;
				Option.ZoneIndex = Player.Hand.IndexOfByPredicate([HandUid](const FDuelCard& C) { return C.Uid == HandUid; });
			}
			else
			{
				Option.Zone = EDuelZone::SpellTrap;
				Option.ZoneIndex = FindSpellZone(Card->Controller, Card->Uid);
			}
		}
		Request.Options.Add(Option);
	}
	FDuelChoiceOption Pass;
	Pass.Id = ResponsePassOptionId;
	Pass.Label = TEXT("Don't respond");
	Request.Options.Add(Pass);
	if (ActiveSide == EDuelOwner::Opponent || Window == EDuelTimingWindow::DamageStep)
	{
		FDuelChoiceOption PassTurn;
		PassTurn.Id = ResponsePassTurnOptionId;
		PassTurn.Label = TEXT("Don't respond this turn");
		Request.Options.Add(PassTurn);
	}
	Request.DefaultOptionIds.Add(ResponsePassOptionId);

	const TArray<FResponseCandidate> Stored = Candidates;
	const int32 RequestId = RequestChoice(Request,
		[this, Stored, OnAnswer](const FDuelChoiceRequest&, const TArray<int32>& OptionIds)
		{
			const int32 OptionId = OptionIds.Num() > 0 ? OptionIds[0] : ResponsePassOptionId;
			if (OptionId == ResponsePassTurnOptionId)
			{
				PlayerPassTurn = TurnNumber;
				Log(TEXT("You will not respond for the rest of this turn."), TEXT("choice"));
			}
			const FResponseCandidate* Chosen = (OptionId >= 1 && OptionId <= Stored.Num())
				? &Stored[OptionId - 1] : nullptr;
			if (EffectRuntime && (!Chosen || Chosen->Kind != EResponseKind::DeferredScript))
			{
				// Declined event Traps do not linger into a later window.
				EffectRuntime->ClearDeferredResponses();
			}
			if (OnAnswer)
			{
				OnAnswer(Chosen);
			}
		});
	return RequestId != 0 && HasPendingChoiceFor(EDuelOwner::Player);
}

bool FDuelEngine::ActivateSetSpellInternal(int32 Uid, FString& OutError)
{
	FDuelCard* Card = FindSpellTrap(Uid);
	if (!Card || !Card->IsSpell())
	{
		OutError = TEXT("That Set Spell is no longer on the field.");
		return false;
	}
	const FString Name = Card->Data.Name;
	const EDuelOwner Side = Card->Controller;
	Card->bFaceUp = true;
	if (EffectRuntime)
	{
		EffectRuntime->RecomputeContinuous();
	}
	if (TryCounterSpell(Side, Other(Side), FindSpellTrap(Uid)))
	{
		if (FDuelCard* Negated = FindSpellTrap(Uid))
		{
			DestroySpellTrap(*Negated, true);
		}
		return true;
	}
	Log(FString::Printf(TEXT("%s %s %s."), *SideRef(Side).Name,
		Side == EDuelOwner::Player ? TEXT("activate") : TEXT("activates"), *Name), TEXT("spell"));
	if (FDuelCard* Placed = FindSpellTrap(Uid))
	{
		FDuelVisualEvent& SpellEvent = EmitVisual(EDuelVisualEventType::Spell, Side, Placed, 0, Name);
		SpellEvent.Zone = FindSpellZone(Side, Uid);
		OnSpellActivated(*Placed);
		if (Side == EDuelOwner::Player)
		{
			++ResultStats.SpellsActivated;
		}
		ResolveSpell(*Placed);
	}
	if (EffectRuntime && !bWinnerSet)
	{
		if (FDuelCard* Live = FindSpellTrap(Uid))
		{
			EffectRuntime->OnActivate(*Live);
		}
	}
	CheckWinner();
	// A one-shot Quick-Play still resolves to the Graveyard when its effect
	// ends the duel.
	CleanupResolvedChainCard(Uid);
	return true;
}

bool FDuelEngine::ActivatePlayerSetCard(int32 Uid, FString& OutError)
{
	FDuelCard* Card = FindSpellTrap(Uid);
	if (!Card || Card->Controller != EDuelOwner::Player || Card->bFaceUp || IsSetTooRecently(*Card))
	{
		OutError = TEXT("That Set card cannot be activated right now.");
		return false;
	}
	if (EffectRuntime && EffectRuntime->IsCardActivationLocked(*Card))
	{
		OutError = TEXT("That card's activation is currently locked.");
		return false;
	}
	if (!HasActivationRequirements(*Card))
	{
		OutError = TEXT("That card's activation requirements are not met.");
		return false;
	}
	if (Card->IsSpell())
	{
		if (Card->Data.Subtype != TEXT("Quick-Play"))
		{
			OutError = TEXT("Only Quick-Play Spells can be activated from a Set position.");
			return false;
		}
		return ActivateSetSpellInternal(Uid, OutError);
	}
	if (!IsManualTrapCard(*Card))
	{
		OutError = TEXT("That Trap answers a specific event; it is offered when that event happens.");
		return false;
	}
	return ActivateTrapInternal(*Card, EDuelOwner::Player, false);
}

bool FDuelEngine::ActivateResponseCandidate(const FResponseCandidate& Candidate)
{
	if (bWinnerSet)
	{
		return false;
	}
	if (Candidate.Kind == EResponseKind::SetCard)
	{
		FString Error;
		if (!ActivatePlayerSetCard(Candidate.CardUid, Error))
		{
			if (!Error.IsEmpty())
			{
				Log(Error, TEXT("choice"));
			}
			return false;
		}
		return true;
	}
	if (Candidate.Kind == EResponseKind::HandQuickPlay)
	{
		FString Error;
		const bool bActivated = ActivateQuickPlayFromHand(Candidate.CardUid, Error);
		if (!bActivated && !Error.IsEmpty()) Log(Error, TEXT("choice"));
		return bActivated;
	}
	if (Candidate.Kind == EResponseKind::DeferredScript && EffectRuntime)
	{
		FDuelCard* Trap = FindSpellTrap(Candidate.CardUid);
		if (!Trap)
		{
			EffectRuntime->ClearDeferredResponses();
			return false;
		}
		const FString TrapName = CardName(*Trap);
		Log(FString::Printf(TEXT("You activate %s!"), *TrapName), TEXT("trap"));
		AnnouncedTrapUid = Candidate.CardUid;
		FDuelVisualEvent& TrapEvent = EmitVisual(EDuelVisualEventType::Trap, EDuelOwner::Player, Trap, 0, TrapName);
		TrapEvent.Zone = FindSpellZone(EDuelOwner::Player, Candidate.CardUid);
		++ResultStats.TrapsActivated;
		{
			const FDuelCard Activated = *Trap;
			EffectRuntime->OnCardActivated(EDuelOwner::Player, true, &Activated);
		}
		Trap = FindSpellTrap(Candidate.CardUid);
		if (bWinnerSet || !Trap)
		{
			EffectRuntime->ClearDeferredResponses();
			return true;
		}
		if (TryCounterTrap(EDuelOwner::Player, EDuelOwner::Opponent, Trap))
		{
			EffectRuntime->ClearDeferredResponses();
			if (FDuelCard* Negated = FindSpellTrap(Candidate.CardUid))
			{
				DestroySpellTrap(*Negated, true);
			}
			Log(FString::Printf(TEXT("%s is negated."), *TrapName), TEXT("trap"));
			return true;
		}
		// The script flips the Trap and sends it to the Graveyard once it has
		// resolved (ContinueAfterTargets).
		return EffectRuntime->RunDeferredResponse(Candidate.DeferredIndex);
	}
	return false;
}

bool FDuelEngine::OpenAttackResponseWindow(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid,
	bool bDirectAllowed)
{
	const FDuelCard* Attacker = FindMonster(AttackerUid);
	if (bWinnerSet || !Attacker)
	{
		return false;
	}
	if (IsPlayerPassingThisTurn())
	{
		if (EffectRuntime)
		{
			EffectRuntime->ClearDeferredResponses();
		}
		return false;
	}
	const FDuelCard* Target = TargetUid > 0 ? FindMonster(TargetUid) : nullptr;

	TArray<FResponseCandidate> Candidates;
	const bool bNoResponses = EffectRuntime && EffectRuntime->AreAttackResponsesLocked(AttackerUid);
	const bool bTrapsLocked = bNoResponses || (EffectRuntime && EffectRuntime->IsTrapActivationLocked(EDuelOwner::Player));
	if (!bTrapsLocked)
	{
		for (const FDuelCard& Card : Player.Spells)
		{
			if (!Card.IsValid() || !Card.IsTrap() || Card.bFaceUp || IsSetTooRecently(Card)
				|| !IsLegacyAttackTrapName(Card.Data.Name))
			{
				continue;
			}
			if (EffectRuntime && EffectRuntime->IsCardActivationLocked(Card))
			{
				continue;
			}
			if (IsName(Card, TEXT("A Hero Emerges")) && Player.Hand.Num() == 0)
			{
				continue;
			}
			FResponseCandidate Candidate;
			Candidate.Kind = EResponseKind::LegacyAttackTrap;
			Candidate.CardUid = Card.Uid;
			Candidate.Label = DescribeResponseCard(Card);
			Candidates.Add(Candidate);
		}
	}
	CollectDeferredScriptResponses(Candidates);
	if (const FDuelCard* Kuriboh = FindMonsterByName(EDuelOwner::Player, TEXT("Winged Kuriboh LV10")))
	{
		if (Kuriboh->bFaceUp && !IsTributeLocked() && !(EffectRuntime && EffectRuntime->IsMonsterEffectLocked()))
		{
			FResponseCandidate Candidate;
			Candidate.Kind = EResponseKind::KuribohLv10;
			Candidate.CardUid = Kuriboh->Uid;
			Candidate.Label = TEXT("Winged Kuriboh LV10 (tribute)");
			Candidates.Add(Candidate);
		}
	}
	if (const FDuelCard* Kuriboh = FindMonsterInHand(EDuelOwner::Player, TEXT("Kuriboh")))
	{
		if (!bNoResponses && !(EffectRuntime && EffectRuntime->IsMonsterEffectLocked()))
		{
			FResponseCandidate Candidate;
			Candidate.Kind = EResponseKind::KuribohFromHand;
			Candidate.CardUid = Kuriboh->Uid;
			Candidate.Label = TEXT("Kuriboh (discard: no damage)");
			Candidates.Add(Candidate);
		}
	}
	if (!bNoResponses)
	{
		CollectSetCardResponses(EDuelTimingWindow::ResponseToAttack, Candidates);
	}
	if (Candidates.Num() == 0)
	{
		return false;
	}

	FString TargetText = TEXT("you directly");
	if (Target)
	{
		TargetText = Target->bFaceUp
			? FString::Printf(TEXT("your %s"), *CardName(*Target))
			: FString(TEXT("your face-down monster"));
	}
	const FString Prompt = FString::Printf(TEXT("%s's %s (%d ATK) attacks %s. Activate a card?"),
		*OpponentDisplayName, *CardName(*Attacker), GetAtk(*Attacker), *TargetText);
	return OpenPlayerResponseWindow(EDuelTimingWindow::ResponseToAttack, Prompt, AttackerUid, Candidates,
		[this, AttackerSide, AttackerUid, TargetUid, bDirectAllowed](const FResponseCandidate* Chosen)
		{
			if (!Chosen)
			{
				ContinueAttackAfterResponses(AttackerSide, AttackerUid, TargetUid, bDirectAllowed);
				return;
			}
			const FResponseCandidate Picked = *Chosen;
			if (Picked.Kind == EResponseKind::LegacyAttackTrap)
			{
				FDuelCard* Trap = FindSpellTrap(Picked.CardUid);
				if (!Trap)
				{
					ContinueAttackAfterResponses(AttackerSide, AttackerUid, TargetUid, bDirectAllowed);
					return;
				}
				RevealActivatedTrap(*Trap, EDuelOwner::Player);
				// The opponent may still answer with Seven Tools of the Bandit.
				const bool bNegated = TryCounterTrap(EDuelOwner::Player, EDuelOwner::Opponent, Trap);
				ContinueAttackAfterTrap(AttackerSide, AttackerUid, TargetUid, bDirectAllowed, Picked.CardUid, bNegated, true);
				return;
			}
			if (Picked.Kind == EResponseKind::KuribohLv10)
			{
				ResolveKuribohLv10(EDuelOwner::Player, AttackerSide);
				return;
			}
			if (Picked.Kind == EResponseKind::KuribohFromHand)
			{
				DiscardKuriboh(EDuelOwner::Player);
				ContinueAttackAfterResponses(AttackerSide, AttackerUid, TargetUid, bDirectAllowed);
				return;
			}
			ActivateResponseCandidate(Picked);
			ContinueAfterPlayerChoices([this, AttackerSide, AttackerUid, TargetUid, bDirectAllowed]()
			{
				if (EffectRuntime && EffectRuntime->ConsumeAttackNegated())
				{
					Log(TEXT("The attack is negated."), TEXT("effect"));
					ResetMultiAttackAfterNegation(AttackerUid);
					return;
				}
				ContinueAttackAfterResponses(AttackerSide, AttackerUid, TargetUid, bDirectAllowed);
			});
		});
}

void FDuelEngine::ResolveLegacySummonTrap(int32 TrapUid, int32 SummonedUid, bool bRevealed)
{
	FDuelCard* Trap = FindSpellTrap(TrapUid);
	FDuelCard ChainedCopy;
	if (!Trap)
	{
		// Destroyed in the chain: Trap Hole / Torrential still resolve.
		const FDuelCard* Gone = FindCard(TrapUid);
		if (Gone && Gone->IsTrap())
		{
			ChainedCopy = *Gone;
			Trap = &ChainedCopy;
		}
	}
	if (bWinnerSet || !Trap)
	{
		return;
	}
	const EDuelOwner TrapSide = Trap->Controller;
	const FString TrapName = CardName(*Trap);
	if (!bRevealed)
	{
		RevealActivatedTrap(*Trap, TrapSide);
	}
	if (TrapName == TEXT("Trap Hole"))
	{
		if (FDuelCard* Target = FindMonster(SummonedUid))
		{
			DestroyMonster(*Target, false, nullptr, false, TEXT("Trap Hole"));
		}
	}
	else if (TrapName == TEXT("Torrential Tribute"))
	{
		DestroyAllMonsters(TEXT("Torrential Tribute"));
	}
	if (FDuelCard* StillThere = FindSpellTrap(TrapUid))
	{
		SendResolvedTrap(StillThere->Uid);
	}
}

bool FDuelEngine::OpenSummonResponseWindow(int32 SummonedUid, bool bNormalSummon)
{
	const FDuelCard* Summoned = FindMonster(SummonedUid);
	if (bWinnerSet || !Summoned)
	{
		return false;
	}
	if (IsPlayerPassingThisTurn())
	{
		if (EffectRuntime)
		{
			EffectRuntime->ClearDeferredResponses();
		}
		return false;
	}
	const bool bOwn = Summoned->Controller == EDuelOwner::Player;
	TArray<FResponseCandidate> Candidates;
	if (EffectRuntime && bNormalSummon && EffectRuntime->AreSummonResponsesLocked(SummonedUid))
	{
		EffectRuntime->ClearDeferredResponses();
		return false;
	}
	const bool bTrapsLocked = EffectRuntime && EffectRuntime->IsTrapActivationLocked(EDuelOwner::Player);
	if (!bTrapsLocked)
	{
		for (const FDuelCard& Card : Player.Spells)
		{
			if (!Card.IsValid() || !Card.IsTrap() || Card.bFaceUp || IsSetTooRecently(Card))
			{
				continue;
			}
			if (EffectRuntime && EffectRuntime->IsCardActivationLocked(Card))
			{
				continue;
			}
			const bool bTrapHole = !bOwn && IsName(Card, TEXT("Trap Hole"))
				&& bNormalSummon && Summoned->bFaceUp && GetAtk(*Summoned) >= 1000;
			// Any Summon will do, but nobody is asked whether to wash away only their own monsters.
			const bool bTorrential = IsName(Card, TEXT("Torrential Tribute")) && (!bOwn || CountMonsters(EDuelOwner::Opponent) > 0);
			if (!bTrapHole && !bTorrential)
			{
				continue;
			}
			FResponseCandidate Candidate;
			Candidate.Kind = EResponseKind::LegacySummonTrap;
			Candidate.CardUid = Card.Uid;
			Candidate.Label = DescribeResponseCard(Card);
			Candidates.Add(Candidate);
		}
	}
	CollectDeferredScriptResponses(Candidates);
	if (!bOwn) CollectSetCardResponses(EDuelTimingWindow::ResponseToSummon, Candidates);
	if (Candidates.Num() == 0)
	{
		return false;
	}
	const FString Prompt = FString::Printf(TEXT("%s %s (%d ATK). Activate a card?"),
		*SideDoes(Summoned->Controller, TEXT("summon")), *CardName(*Summoned), GetAtk(*Summoned));
	return OpenPlayerResponseWindow(EDuelTimingWindow::ResponseToSummon, Prompt, SummonedUid, Candidates,
		[this, SummonedUid](const FResponseCandidate* Chosen)
		{
			if (!Chosen)
			{
				return;
			}
			const FResponseCandidate Picked = *Chosen;
			if (Picked.Kind == EResponseKind::LegacySummonTrap)
			{
				FDuelCard* Trap = FindSpellTrap(Picked.CardUid);
				if (!Trap)
				{
					return;
				}
				const FString TrapName = CardName(*Trap);
				RevealActivatedTrap(*Trap, EDuelOwner::Player);
				if (TryCounterTrap(EDuelOwner::Player, EDuelOwner::Opponent, Trap))
				{
					if (FDuelCard* Negated = FindSpellTrap(Picked.CardUid))
					{
						DestroySpellTrap(*Negated, true);
					}
					Log(FString::Printf(TEXT("%s is negated."), *TrapName), TEXT("trap"));
					return;
				}
				ResolveLegacySummonTrap(Picked.CardUid, SummonedUid, true);
				return;
			}
			ActivateResponseCandidate(Picked);
		});
}

void FDuelEngine::OfferResponsesToOpponentTrap(int32 TrapUid, TFunction<void(bool, bool)> OnDone)
{
	FDuelCard* Trap = FindSpellTrap(TrapUid);
	if (bWinnerSet || !Trap)
	{
		if (OnDone) OnDone(false, false);
		return;
	}
	const EDuelOwner TrapSide = Trap->Controller;
	const EDuelOwner Responder = Other(TrapSide);
	if (Responder == EDuelOwner::Player && UsesPlayerResponseWindows())
	{
		// The player's own counters never fire automatically in this mode.
		if (IsPlayerPassingThisTurn())
		{
			if (OnDone) OnDone(false, false);
			return;
		}
		TArray<FResponseCandidate> Candidates;
		AddCounterCandidates(*Trap, EResponseKind::CounterTrap, Candidates);
		CollectSetCardResponses(EDuelTimingWindow::ResponseToTrap, Candidates);
		if (Candidates.Num() > 0)
		{
			RevealActivatedTrap(*Trap, TrapSide);
			if (EffectRuntime) EffectRuntime->PayActivationCosts(*Trap, true);
			const FString Prompt = FString::Printf(TEXT("%s activates %s. Activate a card in response?"),
				*SideRef(TrapSide).Name, *CardName(*Trap));
			if (OpenPlayerResponseWindow(EDuelTimingWindow::ResponseToTrap, Prompt, TrapUid, Candidates,
				[this, OnDone, Activated = *Trap](const FResponseCandidate* Chosen)
				{
					if (!Chosen)
					{
						if (OnDone) OnDone(false, true);
						return;
					}
					const FResponseCandidate Picked = *Chosen;
					if (Picked.Kind == EResponseKind::CounterTrap)
					{
						ActivateCounterCard(Picked.CardUid, EDuelOwner::Player, Activated, [this, OnDone, Activated](bool bNegated)
						{
							if (bNegated) PayNegatedCosts(Activated);
							if (OnDone) OnDone(bNegated, true);
						});
						return;
					}
					ActivateResponseCandidate(Picked);
					ContinueAfterPlayerChoices([OnDone]()
					{
						if (OnDone) OnDone(false, true);
					});
				}))
			{
				return;
			}
			if (OnDone) OnDone(false, true);
			return;
		}
		if (OnDone) OnDone(false, false);
		return;
	}
	const bool bNegated = TryCounterTrap(TrapSide, Responder, FindSpellTrap(TrapUid));
	if (OnDone) OnDone(bNegated, false);
}

void FDuelEngine::OfferResponsesToOpponentSpell(int32 SpellUid, TFunction<void(bool)> OnDone)
{
	FDuelCard* Spell = FindSpellTrap(SpellUid);
	if (bWinnerSet || !Spell)
	{
		if (OnDone) OnDone(false);
		return;
	}
	const EDuelOwner Caster = Spell->Controller;
	const EDuelOwner Responder = Other(Caster);
	if (Responder == EDuelOwner::Player && UsesPlayerResponseWindows())
	{
		if (IsPlayerPassingThisTurn())
		{
			if (OnDone) OnDone(false);
			return;
		}
		TArray<FResponseCandidate> Candidates;
		AddCounterCandidates(*Spell, EResponseKind::CounterSpell, Candidates);
		CollectSetCardResponses(EDuelTimingWindow::ResponseToActivation, Candidates, SpellUid);
		if (Candidates.Num() > 0)
		{
			if (EffectRuntime) EffectRuntime->PayActivationCosts(*Spell, true);
			const FString Prompt = FString::Printf(TEXT("%s activates %s. Activate a card in response?"),
				*SideRef(Caster).Name, *CardName(*Spell));
			if (OpenPlayerResponseWindow(EDuelTimingWindow::ResponseToActivation, Prompt, SpellUid, Candidates,
				[this, OnDone, Activated = *Spell](const FResponseCandidate* Chosen)
				{
					if (!Chosen)
					{
						if (OnDone) OnDone(false);
						return;
					}
					const FResponseCandidate Picked = *Chosen;
					if (Picked.Kind == EResponseKind::CounterSpell)
					{
						ActivateCounterCard(Picked.CardUid, EDuelOwner::Player, Activated, [this, OnDone, Activated](bool bNegated)
						{
							if (bNegated) PayNegatedCosts(Activated);
							if (OnDone) OnDone(bNegated);
						});
						return;
					}
					ActivateResponseCandidate(Picked);
					ContinueAfterPlayerChoices([OnDone]()
					{
						if (OnDone) OnDone(false);
					});
				}))
			{
				return;
			}
		}
		if (OnDone) OnDone(false);
		return;
	}
	if (OnDone) OnDone(TryCounterSpell(Caster, Responder, FindSpellTrap(SpellUid)));
}

bool FDuelEngine::OpenPhaseResponseWindow(EDuelTimingWindow Window, const FString& Prompt)
{
	if (bWinnerSet || !UsesPlayerResponseWindows() || IsPlayerPassingThisTurn())
	{
		return false;
	}
	TArray<FResponseCandidate> Candidates;
	CollectSetCardResponses(Window, Candidates);
	if (Candidates.Num() == 0)
	{
		return false;
	}
	const FString FullPrompt = Prompt + TEXT(" Activate a Set card?");
	return OpenPlayerResponseWindow(Window, FullPrompt, 0, Candidates,
		[this, Window, Prompt](const FResponseCandidate* Chosen)
		{
			if (!Chosen)
			{
				return;
			}
			const FResponseCandidate Picked = *Chosen;
			ActivateResponseCandidate(Picked);
			// More than one card may be activated in the same phase; offer the
			// window again once this activation has fully resolved.
			ContinueAfterPlayerChoices([this, Window, Prompt]()
			{
				OpenPhaseResponseWindow(Window, Prompt);
			});
		});
}

bool FDuelEngine::OfferDeferredScriptResponses()
{
	if (!EffectRuntime || EffectRuntime->GetDeferredResponseCount() == 0)
	{
		return false;
	}
	if (bWinnerSet || !UsesPlayerResponseWindows() || IsPlayerPassingThisTurn())
	{
		EffectRuntime->ClearDeferredResponses();
		return false;
	}
	TArray<FResponseCandidate> Candidates;
	CollectDeferredScriptResponses(Candidates);
	if (Candidates.Num() == 0)
	{
		EffectRuntime->ClearDeferredResponses();
		return false;
	}
	return OpenPlayerResponseWindow(EDuelTimingWindow::ResponseToSummon,
		TEXT("A Set Trap can respond to what just happened. Activate it?"), 0, Candidates,
		[this](const FResponseCandidate* Chosen)
		{
			if (Chosen)
			{
				const FResponseCandidate Picked = *Chosen;
				ActivateResponseCandidate(Picked);
			}
		});
}

void FDuelEngine::FinishActivatedSpell(int32 Uid, EDuelOwner Side, bool bFieldSpell)
{
	if (bWinnerSet)
	{
		return;
	}
	FDuelCard* Placed = FindSpellTrap(Uid);
	if (!Placed)
	{
		// Destroyed in the chain.  A one-shot Spell still resolves; a card that
		// has to stay on the field to work has nothing left to apply.
		const FDuelCard* Gone = FindCard(Uid);
		if (Gone && !bFieldSpell && !IsPersistentSpellTrap(*Gone))
		{
			FDuelCard Copy = *Gone;
			OnSpellActivated(Copy);
			ResolveSpell(Copy);
			if (EffectRuntime && !bWinnerSet && FindCard(Uid))
			{
				EffectRuntime->OnActivate(Copy);
			}
			CheckWinner();
		}
		else if (Gone)
		{
			Log(FString::Printf(TEXT("%s left the field before it resolved."), *CardName(*Gone)), TEXT("spell"));
		}
		return;
	}
	OnSpellActivated(*Placed);
	if (Side == EDuelOwner::Player)
	{
		++ResultStats.SpellsActivated;
	}
	ResolveSpell(*Placed);
	if (EffectRuntime && !bWinnerSet)
	{
		if (FDuelCard* Live = FindSpellTrap(Uid))
		{
			EffectRuntime->OnActivate(*Live);
		}
	}
	CheckWinner();
	CleanupResolvedChainCard(Uid);
	OfferOwnTurnResponses();
}

void FDuelEngine::ResolveActivatedTrap(int32 Uid, EDuelOwner Side)
{
	if (bWinnerSet)
	{
		return;
	}
	FDuelCard* Placed = FindSpellTrap(Uid);
	if (!Placed)
	{
		return;
	}
	ResolveTrap(*Placed);
	if (EffectRuntime && !bWinnerSet)
	{
		if (FDuelCard* Live = FindSpellTrap(Uid))
		{
			EffectRuntime->OnActivate(*Live);
		}
	}
	CheckWinner();
	if (FDuelCard* Live = FindSpellTrap(Uid))
	{
		if (!IsPersistentSpellTrap(*Live))
		{
			if (HasPendingChoice())
			{
				PendingActivationCleanupUids.Add(Uid);
			}
			else
			{
				// Runs even when the Trap's resolution ended the duel: a
				// one-shot Trap still goes to the Graveyard.  Persistent
				// Traps are skipped above.
				SendResolvedTrap(Uid);
			}
		}
	}
}

// ---------------------------------------------------------------------------
// Player-directed targeting for the legacy card handlers
// ---------------------------------------------------------------------------

TArray<int32> FDuelEngine::LowestValueHandUids(EDuelOwner Side, int32 Count, int32 KeepUid) const
{
	TArray<const FDuelCard*> Hand;
	for (const FDuelCard& Card : SideRef(Side).Hand)
	{
		if (Card.Uid != KeepUid)
		{
			Hand.Add(&Card);
		}
	}
	TArray<int32> Result;
	for (int32 Pick = 0; Pick < Count && Hand.Num() > 0; ++Pick)
	{
		int32 BestIndex = 0;
		int32 BestValue = TNumericLimits<int32>::Max();
		for (int32 I = 0; I < Hand.Num(); ++I)
		{
			// A card that goes back on top of the Deck would only be drawn again.
			const int32 Value = AiCardValue(*Hand[I])
				+ (EffectRuntime && EffectRuntime->ReturnsToDeckTop(Hand[I]->Data.Id) ? 150 : 0);
			if (Value < BestValue)
			{
				BestValue = Value;
				BestIndex = I;
			}
		}
		Result.Add(Hand[BestIndex]->Uid);
		Hand.RemoveAt(BestIndex);
	}
	return Result;
}

void FDuelEngine::ChooseCardsFor(EDuelOwner Chooser, const FDuelCard& Source, const FString& Prompt,
	const TArray<int32>& Uids, int32 Count, const TArray<int32>& Defaults, TFunction<void(const TArray<int32>&)> OnPicked, bool bUpTo,
	int32 MinCount)
{
	if (!OnPicked)
	{
		return;
	}
	Count = FMath::Min(Count, Uids.Num());
	const int32 Min = bUpTo ? 0 : (MinCount == INDEX_NONE ? Count : FMath::Clamp(MinCount, 0, Count));
	if (Count <= 0)
	{
		OnPicked(TArray<int32>());
		return;
	}
	TArray<int32> DefaultPick;
	for (int32 Uid : Defaults)
	{
		if (DefaultPick.Num() < Count && Uids.Contains(Uid) && !DefaultPick.Contains(Uid))
		{
			DefaultPick.Add(Uid);
		}
	}
	for (int32 Uid : Uids)
	{
		if (DefaultPick.Num() >= Count || (bUpTo && DefaultPick.Num() > 0))
		{
			break;
		}
		if (!DefaultPick.Contains(Uid))
		{
			DefaultPick.Add(Uid);
		}
	}
	// The AI keeps its legacy heuristic, and a "choice" with exactly as many
	// candidates as picks needs no question.
	if (Chooser != EDuelOwner::Player || (Uids.Num() == Count && Min == Count))
	{
		OnPicked(Chooser != EDuelOwner::Player ? DefaultPick : Uids);
		return;
	}

	FDuelChoiceRequest Request;
	Request.Type = Count > 1 ? EDuelChoiceType::SelectCards : EDuelChoiceType::SelectCard;
	Request.Prompt = Prompt;
	Request.Side = EDuelOwner::Player;
	Request.MinSelections = Min;
	Request.MaxSelections = Count;
	Request.bCancellable = Min == 0;
	Request.SourceCardUid = Source.Uid;
	Request.SourceCardId = Source.Data.Id;
	Request.DefaultOptionIds = DefaultPick;
	for (int32 Uid : Uids)
	{
		const FDuelCard* Card = FindCard(Uid);
		if (!Card)
		{
			continue;
		}
		FDuelChoiceOption Option;
		Option.Id = Uid;
		Option.CardUid = Uid;
		Option.CardId = Card->Data.Id;
		Option.Label = DescribeChoiceCard(*Card);
		Option.ZoneIndex = FindMonsterZone(Card->Controller, Uid);
		if (Option.ZoneIndex != INDEX_NONE)
		{
			Option.Zone = EDuelZone::Monster;
		}
		else if (FindSpellTrap(Uid))
		{
			Option.Zone = EDuelZone::SpellTrap;
			Option.ZoneIndex = FindSpellZone(Card->Controller, Uid);
		}
		else
		{
			const FDuelSide& State = SideRef(Card->Controller);
			const auto IsIt = [Uid](const FDuelCard& C) { return C.Uid == Uid; };
			Option.Zone = State.Graveyard.ContainsByPredicate(IsIt) ? EDuelZone::Graveyard
				: State.Hand.ContainsByPredicate(IsIt) ? EDuelZone::Hand : EDuelZone::None;
		}
		Request.Options.Add(Option);
	}
	if (Request.Options.Num() < Count)
	{
		OnPicked(DefaultPick);
		return;
	}
	if (RequestChoice(Request, [OnPicked](const FDuelChoiceRequest&, const TArray<int32>& OptionIds)
		{
			OnPicked(OptionIds);
		}) == 0)
	{
		OnPicked(DefaultPick);
	}
}

void FDuelEngine::DiscardChosen(EDuelOwner Side, const FDuelCard& Source, int32 Count, const FString& Reason,
	TFunction<void()> OnDone, int32 KeepUid)
{
	TArray<int32> HandUids;
	for (const FDuelCard& Card : SideRef(Side).Hand)
	{
		if (Card.Uid != KeepUid)
		{
			HandUids.Add(Card.Uid);
		}
	}
	const TArray<int32> Defaults = LowestValueHandUids(Side, Count, KeepUid);
	const FString Prompt = Count == 1
		? FString::Printf(TEXT("Choose a card to discard for %s."), *CardName(Source))
		: FString::Printf(TEXT("Choose %d cards to discard for %s."), Count, *CardName(Source));
	ChooseCardsFor(Side, Source, Prompt, HandUids, Count, Defaults,
		[this, Side, Reason, OnDone](const TArray<int32>& Picked)
		{
			for (int32 Uid : Picked)
			{
				if (bWinnerSet)
				{
					break;
				}
				FDuelSide& State = SideRef(Side);
				const int32 Index = State.Hand.IndexOfByPredicate([Uid](const FDuelCard& C) { return C.Uid == Uid; });
				if (Index == INDEX_NONE)
				{
					continue;
				}
				FDuelCard Discarded = State.Hand[Index];
				State.Hand.RemoveAt(Index);
				EmitVisual(EDuelVisualEventType::Discard, Side, &Discarded, 0, Reason.ToUpper());
				{
					// What follows a discard is what it paid for; a bare discard is the effect itself.
					TGuardValue<bool> Cost(bDiscardIsCost, bDiscardIsCost || OnDone);
					MoveToGrave(Discarded, TEXT("discard"), false);
				}
				Log(FString::Printf(TEXT("%s %s %s."), *State.Name,
					Side == EDuelOwner::Player ? TEXT("discard") : TEXT("discards"), *CardName(Discarded)), TEXT("discard"));
			}
			if (OnDone && !bWinnerSet)
			{
				OnDone();
			}
		});
}

void FDuelEngine::ReviveFromGraveyard(int32 SpellUid, EDuelOwner Side, int32 TargetUid, const FString& Reason, bool bTieSpell)
{
	if (bWinnerSet || TargetUid == 0)
	{
		return;
	}
	FDuelCard Copy;
	if (!RemoveFromZone(Copy, TargetUid))
	{
		return;
	}
	if (!PlaceMonster(Side, Copy, true, EDuelPosition::Attack))
	{
		MoveToGrave(Copy, TEXT("no monster zone"), false);
		return;
	}
	if (FDuelCard* Placed = FindMonster(TargetUid))
	{
		Placed->bSpecialSummoned = true;
		Placed->SummonedBy = Reason;
		if (bTieSpell)
		{
			if (FDuelCard* Spell = FindSpellTrap(SpellUid))
			{
				if (Spell->IsSpell())
				{
					Spell->EquippedToUid = TargetUid;
				}
				Spell->TiedToUid = TargetUid;
			}
		}
		Log(FString::Printf(TEXT("%s revives %s."), *Reason, *CardName(*Placed)), Reason == TEXT("Call of the Haunted") ? TEXT("trap") : TEXT("spell"));
		OnSummon(*Placed, true);
	}
}

// ---------------------------------------------------------------------------
// Chain stack
// ---------------------------------------------------------------------------

EDuelSpellSpeed FDuelEngine::GetSpellSpeed(const FDuelCard& Card) const
{
	if (EffectRuntime)
	{
		const int32 ScriptSpeed = EffectRuntime->GetSpellSpeedOverride(Card.Data.Id);
		if (ScriptSpeed >= 1 && ScriptSpeed <= 3)
		{
			return static_cast<EDuelSpellSpeed>(ScriptSpeed);
		}
	}
	const FDuelActivationRule Rule = ResolveActivationRule(Card);
	if (Rule.SpellSpeedOverride >= 1 && Rule.SpellSpeedOverride <= 3)
	{
		return static_cast<EDuelSpellSpeed>(Rule.SpellSpeedOverride);
	}
	if (Card.IsTrap())
	{
		return (Card.Data.Subtype == TEXT("Counter") || Rule.bCounterTrap)
			? EDuelSpellSpeed::Speed3 : EDuelSpellSpeed::Speed2;
	}
	if (Card.IsSpell())
	{
		return (Card.Data.Subtype == TEXT("Quick-Play") || Rule.bQuickEffect)
			? EDuelSpellSpeed::Speed2 : EDuelSpellSpeed::Speed1;
	}
	if (Card.IsMonster() && Rule.bQuickEffect)
	{
		return EDuelSpellSpeed::Speed2;
	}
	return EDuelSpellSpeed::Speed1;
}

bool FDuelEngine::CanAddChainLink(EDuelSpellSpeed Speed, FString* OutReason) const
{
	if (ChainLinks.Num() == 0)
	{
		if (OutReason) *OutReason = TEXT("No chain is open.");
		return false;
	}
	if (!bEnforceChainSpellSpeeds)
	{
		return true;
	}
	const EDuelSpellSpeed Top = ChainLinks.Last().Speed;
	if (Top == EDuelSpellSpeed::Speed3 && Speed != EDuelSpellSpeed::Speed3)
	{
		if (OutReason) *OutReason = TEXT("Only a Spell Speed 3 card can respond to a Counter Trap.");
		return false;
	}
	if (static_cast<uint8>(Speed) < static_cast<uint8>(Top))
	{
		if (OutReason) *OutReason = TEXT("A chain link cannot be slower than the previous link.");
		return false;
	}
	return true;
}

int32 FDuelEngine::StartChain(const FDuelChainLink& Link, FString& OutError)
{
	if (ChainLinks.Num() > 0)
	{
		OutError = TEXT("A chain is already open.");
		return 0;
	}
	return AddChainLink(Link, OutError);
}

int32 FDuelEngine::AddChainLink(const FDuelChainLink& Link, FString& OutError)
{
	if (bWinnerSet)
	{
		OutError = TEXT("The duel is over.");
		return 0;
	}
	if (ChainLinks.Num() > 0 && !CanAddChainLink(Link.Speed, &OutError))
	{
		return 0;
	}

	FDuelChainLink Stored = Link;
	if (Stored.CardUid > 0)
	{
		const FDuelCard* Card = FindCard(Stored.CardUid);
		if (!Card)
		{
			OutError = TEXT("That chain card is no longer on the field or in a known zone.");
			return 0;
		}
		if (Stored.CardId <= 0)
		{
			Stored.CardId = Card->Data.Id;
		}
		if (Stored.Label.IsEmpty())
		{
			Stored.Label = Card->Data.Name;
		}
	}
	Stored.LinkIndex = ChainLinks.Num() + 1;
	Stored.bResolved = false;
	ChainLinks.Add(Stored);
	if (EffectRuntime)
	{
		EffectRuntime->OnChain(Stored);
	}
	Log(FString::Printf(TEXT("Chain link %d: %s (Spell Speed %d)."), Stored.LinkIndex,
		Stored.Label.IsEmpty() ? TEXT("effect") : *Stored.Label, static_cast<int32>(Stored.Speed)), TEXT("chain"));
	EmitVisual(EDuelVisualEventType::Effect, Stored.Controller, FindCard(Stored.CardUid), Stored.LinkIndex,
		Stored.Label.IsEmpty() ? TEXT("CHAIN") : Stored.Label);
	return Stored.LinkIndex;
}

bool FDuelEngine::NegateChainLink(int32 ChainLinkNumber, FString& OutError)
{
	for (FDuelChainLink& Link : ChainLinks)
	{
		if (Link.LinkIndex == ChainLinkNumber)
		{
			if (Link.bResolved)
			{
				OutError = TEXT("That chain link has already resolved.");
				return false;
			}
			Link.bNegated = true;
			Log(FString::Printf(TEXT("Chain link %d (%s) is negated."), Link.LinkIndex,
				Link.Label.IsEmpty() ? TEXT("effect") : *Link.Label), TEXT("chain"));
			return true;
		}
	}
	OutError = TEXT("That chain link does not exist.");
	return false;
}

void FDuelEngine::ExecuteChainLinkCard(FDuelChainLink& Link)
{
	if (!Link.bCardEffect || Link.CardUid <= 0)
	{
		return;
	}
	// D8: resolve from the Spell/Trap/Field zones only.  A chain card that was
	// destroyed (or moved) by an earlier-resolving link must not be re-resolved
	// from (or have bFaceUp flipped on) a Graveyard/Hand copy.
	FDuelCard* Card = FindSpellTrap(Link.CardUid);
	if (!Card)
	{
		return;
	}
	Card->bFaceUp = true;
	if (Card->IsSpell())
	{
		ResolveSpell(*Card);
	}
	else if (Card->IsTrap())
	{
		ResolveTrap(*Card);
	}
}

void FDuelEngine::CleanupResolvedChainCard(int32 CardUid)
{
	FDuelCard* Card = FindSpellTrap(CardUid);
	if (!Card || !Card->bFaceUp || IsPersistentSpellTrap(*Card))
	{
		// The card left the field or stays there by design, but a cleanup
		// deferred behind an earlier choice must not be stranded.
		FlushPendingActivationCleanup();
		return;
	}
	if (HasPendingChoice())
	{
		PendingActivationCleanupUids.Add(CardUid);
		return;
	}
	FDuelCard Copy;
	if (RemoveFromZone(Copy, CardUid))
	{
		MoveToGrave(Copy, TEXT("resolve"), true);
	}

	// Resolve any cleanup that was waiting on an earlier choice.  The current
	// card has already left the field, so this cannot destroy it mid-cleanup.
	FlushPendingActivationCleanup();
}

int32 FDuelEngine::ResolveChain(FString& OutError)
{
	if (ChainLinks.Num() == 0)
	{
		OutError = TEXT("There is no chain to resolve.");
		return 0;
	}

	TArray<FDuelChainLink> Pending = ChainLinks;
	ChainLinks.Reset();
	LastResolvedChain.Reset();
	ResolvedChainOrder.Reset();

	for (int32 I = Pending.Num() - 1; I >= 0; --I)
	{
		FDuelChainLink Link = Pending[I];
		Link.bResolved = true;
		LastResolvedChain.Add(Link);
		ResolvedChainOrder.Add(Link.CardUid);
		if (Link.bNegated)
		{
			Log(FString::Printf(TEXT("Chain link %d (%s) resolves negated."), Link.LinkIndex,
				Link.Label.IsEmpty() ? TEXT("effect") : *Link.Label), TEXT("chain"));
			// A negated one-shot Spell/Trap still leaves the field after its
			// activation resolves; otherwise it would stay face-up forever.
			if (Link.bCardEffect)
			{
				CleanupResolvedChainCard(Link.CardUid);
			}
			if (bWinnerSet)
			{
				break;
			}
			continue;
		}

		ExecuteChainLinkCard(Link);
		if (Link.EffectId != 0 && ChainEffectResolver)
		{
			ChainEffectResolver(Link);
		}
		else if (Link.EffectId != 0)
		{
			Log(FString::Printf(TEXT("Chain link %d resolves effect %d."), Link.LinkIndex, Link.EffectId), TEXT("chain"));
		}
		if (Link.bCardEffect)
		{
			CleanupResolvedChainCard(Link.CardUid);
		}
		if (!bWinnerSet)
		{
			CheckWinner();
		}

		if (bWinnerSet)
		{
			break;
		}
	}

	Log(FString::Printf(TEXT("Chain resolved in reverse order (%d link(s))."), LastResolvedChain.Num()), TEXT("chain"));
	return LastResolvedChain.Num();
}

void FDuelEngine::ClearChain()
{
	ChainLinks.Reset();
}

// ---------------------------------------------------------------------------
// Activation windows / timing
// ---------------------------------------------------------------------------

EDuelTimingWindow FDuelEngine::GetCurrentTimingWindow() const
{
	if (bWinnerSet)
	{
		return EDuelTimingWindow::None;
	}
	if (bDamageStepWindow)
	{
		return EDuelTimingWindow::DamageStep;
	}
	switch (Phase)
	{
	case EDuelPhase::Main1: return EDuelTimingWindow::Main1;
	case EDuelPhase::Main2: return EDuelTimingWindow::Main2;
	case EDuelPhase::Battle: return EDuelTimingWindow::Battle;
	default: return EDuelTimingWindow::None;
	}
}

FDuelActivationRule FDuelEngine::ResolveActivationRule(const FDuelCard& Card) const
{
	if (const FDuelActivationRule* Found = ActivationRules.Find(Card.Data.Id))
	{
		return *Found;
	}
	FDuelActivationRule Rule;
	Rule.Mode = Card.IsTrap() ? EDuelActivationMode::Automatic : EDuelActivationMode::Manual;
	Rule.bQuickEffect = Card.IsSpell() && Card.Data.Subtype == TEXT("Quick-Play");
	Rule.bCounterTrap = Card.IsTrap() && Card.Data.Subtype == TEXT("Counter");
	return Rule;
}

EDuelActivationMode FDuelEngine::GetActivationMode(const FDuelCard& Card) const
{
	return ResolveActivationRule(Card).Mode;
}

bool FDuelEngine::IsActivationLegal(const FDuelCard& Card, EDuelTimingWindow Window, FString* OutReason) const
{
	auto Fail = [OutReason](const TCHAR* Reason)
	{
		if (OutReason) *OutReason = Reason;
		return false;
	};

	if (Window == EDuelTimingWindow::None)
	{
		return Fail(TEXT("There is no timing window for that activation."));
	}

	const FDuelActivationRule Rule = ResolveActivationRule(Card);
	const bool bResponseWindow = IsResponseTimingWindow(Window);
	const bool bMainWindow = IsMainTimingWindow(Window);
	// Open game-state windows where Spell Speed 2 cards may be activated
	// without anything to respond to: the Battle Phase, the Standby and End
	// Phases, and the Damage Step for the few cards allowed there (see below).
	const bool bOpenSpeed2Window = Window == EDuelTimingWindow::Battle
		|| Window == EDuelTimingWindow::DamageStep
		|| Window == EDuelTimingWindow::StandbyPhase
		|| Window == EDuelTimingWindow::EndPhase;
	const bool bQuickPlay = Rule.bQuickEffect
		|| (Card.IsSpell() && Card.Data.Subtype == TEXT("Quick-Play"));
	const bool bCounterTrap = Rule.bCounterTrap
		|| (Card.IsTrap() && Card.Data.Subtype == TEXT("Counter"));

	if (Rule.AllowedWindows.Num() > 0)
	{
		if (!IsWindowInList(Rule.AllowedWindows, Window))
		{
			return Fail(TEXT("That card cannot be activated in this timing window."));
		}
	}
	else if (Card.IsSpell())
	{
		if (bQuickPlay)
		{
			if (!bMainWindow && !bOpenSpeed2Window && !bResponseWindow)
			{
				return Fail(TEXT("Quick-Play Spells can be activated from the hand during your Main or Battle Phase, or as a chain response."));
			}
		}
		else if (!bMainWindow)
		{
			return Fail(TEXT("Normal Spells can only be activated during your Main Phase."));
		}
	}
	else if (Card.IsTrap())
	{
		if (bCounterTrap)
		{
			if (!bResponseWindow)
			{
				return Fail(TEXT("Counter Traps can only be activated in response to an activation, Summon or attack."));
			}
		}
		else if (!bMainWindow && !bOpenSpeed2Window && !bResponseWindow)
		{
			return Fail(TEXT("That Trap cannot be activated in this timing window."));
		}
	}
	else if (Card.IsMonster())
	{
		if (!bMainWindow && !(Rule.bQuickEffect && (Window == EDuelTimingWindow::Battle || bResponseWindow)))
		{
			return Fail(TEXT("That monster effect cannot be activated in this timing window."));
		}
	}
	else
	{
		return Fail(TEXT("That card has no activatable effect."));
	}

	if (bCounterTrap && !bResponseWindow)
	{
		return Fail(TEXT("Counter Traps can only be activated in a response window."));
	}
	// Only Counter Traps and cards that change ATK or DEF are fast enough for
	// the Damage Step, whether they open a chain or answer one.
	if ((Window == EDuelTimingWindow::DamageStep || (bDamageStepWindow && bResponseWindow && !bCounterTrap))
		&& !(EffectRuntime && EffectRuntime->IsBattleTrick(Card))
		&& !Rule.AllowedWindows.Contains(EDuelTimingWindow::DamageStep)
		&& !Rule.AllowedWindows.Contains(EDuelTimingWindow::Any))
	{
		return Fail(TEXT("Cards cannot normally be activated during the Damage Step."));
	}
	return true;
}

bool FDuelEngine::IsAutomaticTrapTimingAllowed(const FDuelCard& Card, EDuelTimingWindow Window) const
{
	if (!bEnforceActivationTiming)
	{
		return true;
	}
	if (bLegacyAutomaticTraps)
	{
		return true;
	}
	if (GetActivationMode(Card) == EDuelActivationMode::Manual)
	{
		return false;
	}
	return IsActivationLegal(Card, Window, nullptr);
}

bool FDuelEngine::ActivateCounterTrapResponse(int32 TrapUid, int32 TargetChainLinkNumber, FString& OutError)
{
	FDuelCard* Trap = FindSpellTrap(TrapUid);
	if (!Trap || !Trap->IsTrap())
	{
		OutError = TEXT("That Counter Trap is not available.");
		return false;
	}
	const bool bCounter = Trap->Data.Subtype == TEXT("Counter") || ResolveActivationRule(*Trap).bCounterTrap;
	if (!bCounter)
	{
		OutError = TEXT("That card is not a Counter Trap.");
		return false;
	}
	if (Trap->bFaceUp || IsSetTooRecently(*Trap))
	{
		OutError = TEXT("That Counter Trap cannot be activated yet.");
		return false;
	}
	if (EffectRuntime && EffectRuntime->IsCardActivationLocked(*Trap))
	{
		OutError = TEXT("Trap activation is currently locked.");
		return false;
	}
	if (!IsActivationLegal(*Trap, EDuelTimingWindow::ResponseToActivation, &OutError))
	{
		return false;
	}
	if (ChainLinks.Num() == 0 || ChainLinks.Last().LinkIndex != TargetChainLinkNumber)
	{
		OutError = TEXT("A Counter Trap must respond to the most recent chain link.");
		return false;
	}

	FDuelChainLink Link;
	Link.CardUid = Trap->Uid;
	Link.CardId = Trap->Data.Id;
	Link.Controller = Trap->Controller;
	Link.Speed = EDuelSpellSpeed::Speed3;
	Link.LinkType = EDuelChainLinkType::Trap;
	Link.Label = Trap->Data.Name;
	Link.bCardEffect = true;
	const int32 CounterTrapUid = Trap->Uid;
	const EDuelOwner TrapController = Trap->Controller;
	const FString TrapName = Trap->Data.Name;
	if (AddChainLink(Link, OutError) == 0)
	{
		return false;
	}
	// OnChain may have mutated the board, so re-fetch instead of using the
	// pre-activation pointer.
	if (FDuelCard* LiveTrap = FindSpellTrap(CounterTrapUid))
	{
		LiveTrap->bFaceUp = true;
		if (EffectRuntime)
		{
			EffectRuntime->OnCounterTrapResponse(*LiveTrap, TargetChainLinkNumber);
		}
	}
	if (ChainLinks.IsValidIndex(TargetChainLinkNumber - 1)
		&& !ChainLinks[TargetChainLinkNumber - 1].bNegated)
	{
		if (!NegateChainLink(TargetChainLinkNumber, OutError))
		{
			return false;
		}
	}
	if (TrapController == EDuelOwner::Player)
	{
		++ResultStats.TrapsActivated;
	}
	Log(FString::Printf(TEXT("%s %s in response to chain link %d."),
		*SideDoes(TrapController, TEXT("activate")), *TrapName, TargetChainLinkNumber), TEXT("trap"));
	return true;
}

// ---------------------------------------------------------------------------
// Deck validation / banned list
// ---------------------------------------------------------------------------

FDuelDeckValidationResult FDuelEngine::ValidateDeck(const TArray<int32>& Main, const TArray<int32>& Extra) const
{
	FDuelDeckValidationResult Result;
	Result.MainCount = Main.Num();
	Result.ExtraCount = Extra.Num();

	if (Main.Num() < BannedList.MinMain)
	{
		Result.AddError(FString::Printf(TEXT("Main Deck has %d cards; at least %d are required."), Main.Num(), BannedList.MinMain));
	}
	if (Main.Num() > BannedList.MaxMain)
	{
		Result.AddError(FString::Printf(TEXT("Main Deck has %d cards; at most %d are allowed."), Main.Num(), BannedList.MaxMain));
	}
	if (Extra.Num() > BannedList.MaxExtra)
	{
		Result.AddError(FString::Printf(TEXT("Extra Deck has %d cards; at most %d are allowed."), Extra.Num(), BannedList.MaxExtra));
	}
	if (!Database)
	{
		Result.AddWarning(TEXT("Card database is not available; card existence was not checked."));
	}

	TMap<int32, int32> MainCounts;
	TMap<int32, int32> ExtraCounts;
	TMap<int32, int32> CombinedCounts;
	for (int32 CardId : Main)
	{
		++MainCounts.FindOrAdd(CardId);
		++CombinedCounts.FindOrAdd(CardId);
		if (CardId <= 0)
		{
			Result.AddError(TEXT("Main Deck contains an invalid card id."));
		}
		else if (Database && !Database->FindCard(CardId))
		{
			Result.AddError(FString::Printf(TEXT("Main Deck contains unknown card %d."), CardId));
		}
		else if (Database)
		{
			const FCardRecord* Record = Database->FindCard(CardId);
			if (Record && Record->CardType.Contains(TEXT("Fusion")))
			{
				Result.AddError(FString::Printf(TEXT("Main Deck contains Fusion Monster %s (%d); Fusion Monsters belong in the Extra Deck."),
					*Record->Name, CardId));
			}
		}
	}
	for (int32 CardId : Extra)
	{
		++ExtraCounts.FindOrAdd(CardId);
		++CombinedCounts.FindOrAdd(CardId);
		if (CardId <= 0)
		{
			Result.AddError(TEXT("Extra Deck contains an invalid card id."));
			continue;
		}
		if (Database)
		{
			const FCardRecord* Record = Database->FindCard(CardId);
			if (!Record)
			{
				Result.AddError(FString::Printf(TEXT("Extra Deck contains unknown card %d."), CardId));
			}
			else if (!Record->CardType.Contains(TEXT("Fusion")))
			{
				Result.AddError(FString::Printf(TEXT("Extra Deck card %s (%d) is not a Fusion Monster."),
					*Record->Name, CardId));
			}
		}
	}

	auto CheckCopies = [&Result, this](const TMap<int32, int32>& Counts, const TCHAR* ZoneName)
	{
		for (const TPair<int32, int32>& Pair : Counts)
		{
			const int32 CardId = Pair.Key;
			const int32 Count = Pair.Value;
			const int32 Limit = BannedList.GetLimit(CardId);
			const int32 CopyLimit = FMath::Min(Limit, BannedList.MaxCopies);
			if (Limit == 0)
			{
				Result.AddError(FString::Printf(TEXT("%s contains banned card %d."), ZoneName, CardId));
			}
			else if (Count > CopyLimit)
			{
				const FString Reason = BannedList.GetReason(CardId);
				Result.AddError(FString::Printf(TEXT("%s contains %d copies of card %d; the limit is %d%s."),
					ZoneName, Count, CardId, CopyLimit,
					Reason.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" (%s)"), *Reason)));
			}
			if (Count > BannedList.MaxCopies)
			{
				Result.AddError(FString::Printf(TEXT("%s contains %d copies of card %d; at most %d are allowed."),
					ZoneName, Count, CardId, BannedList.MaxCopies));
			}
		}
	};
	CheckCopies(MainCounts, TEXT("Main Deck"));
	CheckCopies(ExtraCounts, TEXT("Extra Deck"));

	for (const TPair<int32, int32>& Pair : CombinedCounts)
	{
		const int32 CopyLimit = FMath::Min(BannedList.GetLimit(Pair.Key), BannedList.MaxCopies);
		if (Pair.Value > CopyLimit)
		{
			const FString Reason = BannedList.GetReason(Pair.Key);
			Result.AddError(FString::Printf(TEXT("Card %d appears %d times across the Main and Extra Decks; the combined limit is %d%s."),
				Pair.Key, Pair.Value, CopyLimit,
				Reason.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" (%s)"), *Reason)));
		}
	}
	return Result;
}

bool FDuelEngine::LoadBannedListFromJson(const FString& JsonText, FString& OutError)
{
	TSharedPtr<FJsonValue> RootValue;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootValue) || !RootValue.IsValid())
	{
		OutError = TEXT("The banned-list JSON could not be parsed.");
		return false;
	}

	FDuelBannedListRuleset NewRules;
	auto ReadIdAndLimit = [&NewRules, &OutError](const TSharedPtr<FJsonObject>& Object) -> bool
	{
		if (!Object.IsValid())
		{
			OutError = TEXT("A banned-list entry must be an object.");
			return false;
		}
		double IdNumber = 0.0;
		double LimitNumber = 3.0;
		if (!Object->TryGetNumberField(TEXT("id"), IdNumber)
			&& !Object->TryGetNumberField(TEXT("card_id"), IdNumber)
			&& !Object->TryGetNumberField(TEXT("cardId"), IdNumber))
		{
			OutError = TEXT("A banned-list entry is missing its card id.");
			return false;
		}
		Object->TryGetNumberField(TEXT("limit"), LimitNumber);
		const int32 CardId = static_cast<int32>(IdNumber);
		const int32 Limit = FMath::Clamp(static_cast<int32>(LimitNumber), 0, 3);
		if (CardId <= 0)
		{
			OutError = TEXT("A banned-list entry has an invalid card id.");
			return false;
		}
		FString Reason;
		Object->TryGetStringField(TEXT("reason"), Reason);
		NewRules.SetLimit(CardId, Limit, Reason);
		return true;
	};

	auto ReadIdArray = [&NewRules](const TArray<TSharedPtr<FJsonValue>>* Values, int32 DefaultLimit)
	{
		if (!Values)
		{
			return;
		}
		for (const TSharedPtr<FJsonValue>& Value : *Values)
		{
			if (!Value.IsValid())
			{
				continue;
			}
			double IdNumber = 0.0;
			if (Value->TryGetNumber(IdNumber))
			{
				const int32 CardId = static_cast<int32>(IdNumber);
				if (CardId > 0)
				{
					NewRules.SetLimit(CardId, DefaultLimit);
				}
				continue;
			}
			const TSharedPtr<FJsonObject> Object = Value->AsObject();
			if (!Object.IsValid())
			{
				continue;
			}
			if (!Object->TryGetNumberField(TEXT("card_id"), IdNumber)
				&& !Object->TryGetNumberField(TEXT("id"), IdNumber))
			{
				continue;
			}
			double LimitNumber = static_cast<double>(DefaultLimit);
			Object->TryGetNumberField(TEXT("limit"), LimitNumber);
			FString Reason;
			Object->TryGetStringField(TEXT("reason"), Reason);
			const int32 CardId = static_cast<int32>(IdNumber);
			if (CardId > 0)
			{
				NewRules.SetLimit(CardId,
					FMath::Clamp(static_cast<int32>(LimitNumber), 0, 3), Reason);
			}
		}
	};

	if (RootValue->Type == EJson::Array)
	{
		const TArray<TSharedPtr<FJsonValue>>& RootArray = RootValue->AsArray();
		for (const TSharedPtr<FJsonValue>& Value : RootArray)
		{
			if (!Value.IsValid() || !Value->AsObject().IsValid())
			{
				OutError = TEXT("A banned-list array entry must be an object.");
				return false;
			}
			if (!ReadIdAndLimit(Value->AsObject()))
			{
				return false;
			}
		}
	}
	else
	{
		const TSharedPtr<FJsonObject> Root = RootValue->AsObject();
		if (!Root.IsValid())
		{
			OutError = TEXT("The banned-list JSON must be an object or an array.");
			return false;
		}
		Root->TryGetStringField(TEXT("ruleset_id"), NewRules.RulesetId);
		const TSharedPtr<FJsonObject>* RulesObject = nullptr;
		if (Root->TryGetObjectField(TEXT("rules"), RulesObject) && RulesObject && RulesObject->IsValid())
		{
			double Number = 0.0;
			if ((*RulesObject)->TryGetNumberField(TEXT("min_main"), Number))
			{
				NewRules.MinMain = FMath::Clamp(static_cast<int32>(Number), 1, 200);
			}
			if ((*RulesObject)->TryGetNumberField(TEXT("max_main"), Number))
			{
				NewRules.MaxMain = FMath::Clamp(static_cast<int32>(Number), 1, 200);
			}
			if ((*RulesObject)->TryGetNumberField(TEXT("max_extra"), Number))
			{
				// The release gate follows the 2006 Fusion Deck cap (15), even
				// when an older A06 rules file still advertises 20.
				NewRules.MaxExtra = FMath::Clamp(static_cast<int32>(Number), 0, 15);
			}
			if ((*RulesObject)->TryGetNumberField(TEXT("max_copies"), Number))
			{
				NewRules.MaxCopies = FMath::Clamp(static_cast<int32>(Number), 1, 10);
			}
			if (NewRules.MaxMain < NewRules.MinMain)
			{
				NewRules.MaxMain = NewRules.MinMain;
			}
		}
		const TArray<TSharedPtr<FJsonValue>>* Entries = nullptr;
		if (Root->TryGetArrayField(TEXT("cards"), Entries))
		{
			for (const TSharedPtr<FJsonValue>& Value : *Entries)
			{
				const TSharedPtr<FJsonObject> Object = Value.IsValid() ? Value->AsObject() : TSharedPtr<FJsonObject>();
				if (!ReadIdAndLimit(Object))
				{
					return false;
				}
			}
		}
		const TArray<TSharedPtr<FJsonValue>>* Banned = nullptr;
		const TArray<TSharedPtr<FJsonValue>>* Limited = nullptr;
		const TArray<TSharedPtr<FJsonValue>>* SemiLimited = nullptr;
		Root->TryGetArrayField(TEXT("banned"), Banned);
		Root->TryGetArrayField(TEXT("limited"), Limited);
		Root->TryGetArrayField(TEXT("semi_limited"), SemiLimited);
		ReadIdArray(Banned, 0);
		ReadIdArray(Limited, 1);
		ReadIdArray(SemiLimited, 2);
		if (!Entries && !Banned && !Limited && !SemiLimited)
		{
			OutError = TEXT("The banned-list JSON has no 'cards', 'banned', 'limited' or 'semi_limited' data.");
			return false;
		}
	}

	BannedList = NewRules;
	return true;
}

bool FDuelEngine::LoadBannedListFromFile(const FString& FilePath, FString& OutError)
{
	FString JsonText;
	if (!FFileHelper::LoadFileToString(JsonText, *FilePath))
	{
		OutError = FString::Printf(TEXT("Could not read banned-list file '%s'."), *FilePath);
		return false;
	}
	return LoadBannedListFromJson(JsonText, OutError);
}

bool FDuelEngine::LoadDefaultBannedList(FString& OutError)
{
	const FString Path = FPaths::ProjectContentDir() / TEXT("Data/Rules/banned_limited.json");
	return LoadBannedListFromFile(Path, OutError);
}

// ---------------------------------------------------------------------------
// Scenario / puzzle / exam setup
// ---------------------------------------------------------------------------

bool FDuelEngine::SetupScenarioSide(EDuelOwner Side, const FDuelScenario& Scenario, FString& OutError)
{
	FDuelSide& State = SideRef(Side);
	State = FDuelSide();
	State.Owner = Side;
	State.Name = Side == EDuelOwner::Player ? TEXT("You") : OpponentDisplayName;
	State.LP = Side == EDuelOwner::Player ? Scenario.PlayerLp : Scenario.OpponentLp;
	State.Monsters.SetNum(5);
	State.Spells.SetNum(5);

	const TArray<int32>& DeckCards = Side == EDuelOwner::Player ? Scenario.PlayerDeck : Scenario.OpponentDeck;
	for (int32 I = DeckCards.Num() - 1; I >= 0; --I)
	{
		if (DeckCards[I] > 0)
		{
			State.Deck.Add(MakeCard(DeckCards[I], Side, false));
		}
	}
	const TArray<int32>& HandCards = Side == EDuelOwner::Player ? Scenario.PlayerHand : Scenario.OpponentHand;
	for (int32 CardId : HandCards)
	{
		if (CardId > 0) State.Hand.Add(MakeCard(CardId, Side, false));
	}
	const TArray<int32>& GraveCards = Side == EDuelOwner::Player ? Scenario.PlayerGraveyard : Scenario.OpponentGraveyard;
	for (int32 CardId : GraveCards)
	{
		if (CardId > 0)
		{
			FDuelCard Card = MakeCard(CardId, Side, false);
			Card.bFaceUp = true;
			State.Graveyard.Add(Card);
		}
	}
	for (int32 CardId : Side == EDuelOwner::Player ? Scenario.PlayerBanished : Scenario.OpponentBanished)
	{
		if (CardId > 0)
		{
			FDuelCard Card = MakeCard(CardId, Side, false);
			Card.bFaceUp = true;
			State.Banished.Add(Card);
		}
	}
	const TArray<int32>& ExtraCards = Side == EDuelOwner::Player ? Scenario.PlayerExtra : Scenario.OpponentExtra;
	for (int32 CardId : ExtraCards)
	{
		if (CardId > 0) State.Extra.Add(MakeCard(CardId, Side, true));
	}

	const TArray<FDuelScenarioCard>& FieldCards = Side == EDuelOwner::Player ? Scenario.PlayerField : Scenario.OpponentField;
	for (const FDuelScenarioCard& Spec : FieldCards)
	{
		if (Spec.CardId <= 0)
		{
			continue;
		}
		if (Spec.Zone == EDuelZone::Monster)
		{
			FDuelCard Card = MakeCard(Spec.CardId, Spec.bStolen ? Other(Side) : Side, false);
			const EDuelPosition Position = (Spec.bDefense || Spec.bFaceDown) ? EDuelPosition::Defense : EDuelPosition::Attack;
			if (!PlaceMonster(Side, Card, !Spec.bFaceDown, Position, Spec.ZoneIndex))
			{
				OutError = FString::Printf(TEXT("Scenario monster %d could not be placed."), Spec.CardId);
				return false;
			}
			if (State.Monsters.IsValidIndex(Spec.ZoneIndex)) State.Monsters[Spec.ZoneIndex].bSpecialSummoned = Spec.bSpecialSummoned;
		}
		else if (Spec.Zone == EDuelZone::SpellTrap)
		{
			FDuelCard Card = MakeCard(Spec.CardId, Side, false);
			if (IsFieldSpellCard(Card))
			{
				if (!PlaceSpellTrap(Side, Card, !Spec.bFaceDown, true))
				{
					OutError = FString::Printf(TEXT("Scenario Field Spell %d could not be placed."), Spec.CardId);
					return false;
				}
			}
			else if (Spec.ZoneIndex >= 0 && Spec.ZoneIndex < State.Spells.Num())
			{
				if (Spec.AttachedTo != INDEX_NONE)
				{
					if (!State.Monsters.IsValidIndex(Spec.AttachedTo) || !State.Monsters[Spec.AttachedTo].IsValid())
					{
						OutError = FString::Printf(TEXT("Scenario card %d is attached to an empty zone."), Spec.CardId);
						return false;
					}
					Card.EquippedToUid = Card.IsTrap() ? 0 : State.Monsters[Spec.AttachedTo].Uid;
					// What revived the monster also keeps it there; a plain Equip Spell only sits on it.
					if (State.Monsters[Spec.AttachedTo].bSpecialSummoned) Card.TiedToUid = State.Monsters[Spec.AttachedTo].Uid;
				}
				if (State.Spells[Spec.ZoneIndex].IsValid())
				{
					OutError = FString::Printf(TEXT("Scenario Spell/Trap zone %d is already occupied."), Spec.ZoneIndex);
					return false;
				}
				Card.Controller = Side;
				Card.bFaceUp = !Spec.bFaceDown;
				Card.Position = EDuelPosition::Attack;
				Card.SetTurn = Card.bFaceUp ? -1 : TurnNumber;
				State.Spells[Spec.ZoneIndex] = Card;
			}
			else if (!PlaceSpellTrap(Side, Card, !Spec.bFaceDown, false))
			{
				OutError = FString::Printf(TEXT("Scenario Spell/Trap %d could not be placed."), Spec.CardId);
				return false;
			}
		}
		else if (Spec.Zone == EDuelZone::Field)
		{
			FDuelCard Card = MakeCard(Spec.CardId, Side, false);
			if (!PlaceSpellTrap(Side, Card, !Spec.bFaceDown, true))
			{
				OutError = FString::Printf(TEXT("Scenario Field Spell %d could not be placed."), Spec.CardId);
				return false;
			}
		}
		else if (Spec.Zone == EDuelZone::Hand)
		{
			State.Hand.Add(MakeCard(Spec.CardId, Side, false));
		}
		else if (Spec.Zone == EDuelZone::Deck)
		{
			State.Deck.Insert(MakeCard(Spec.CardId, Side, false), 0);
		}
		else if (Spec.Zone == EDuelZone::Graveyard)
		{
			State.Graveyard.Add(MakeCard(Spec.CardId, Side, false));
		}
		else if (Spec.Zone == EDuelZone::Banished)
		{
			State.Banished.Add(MakeCard(Spec.CardId, Side, false));
		}
		else if (Spec.Zone == EDuelZone::Extra)
		{
			State.Extra.Add(MakeCard(Spec.CardId, Side, true));
		}
	}
	return true;
}

bool FDuelEngine::StartScenario(const FDuelScenario& Scenario, FString& OutError)
{
	OutError.Reset();
	if (!Database)
	{
		OutError = TEXT("A card database is required to start a scenario.");
		return false;
	}

	ResetDuelState();
	bStarted = true;
	bScenarioActive = true;
	ActiveScenario = Scenario;
	ScenarioPlayerTurns = 0;
	ScenarioElapsedSeconds = 0.f;
	bScenarioObjectiveComplete = false;
	ResultStats.Mode = Scenario.Mode.IsEmpty() ? TEXT("puzzle") : Scenario.Mode;
	if (Scenario.Seed != 0)
	{
		Random.Initialize(Scenario.Seed);
	}

	PlayerDeckId = Scenario.Id.IsEmpty() ? TEXT("scenario") : FString::Printf(TEXT("scenario:%s"), *Scenario.Id);
	OpponentDeckId = PlayerDeckId;
	OpponentCharacterId = Scenario.Id.IsEmpty() ? TEXT("puzzle") : Scenario.Id;
	OpponentDisplayName = !Scenario.OpponentName.IsEmpty() ? Scenario.OpponentName : Scenario.Name.IsEmpty() ? FString(TEXT("Opponent")) : Scenario.Name;
	Opponent.Name = OpponentDisplayName;
	Player.Name = TEXT("You");

	if (!SetupScenarioSide(EDuelOwner::Player, Scenario, OutError)
		|| !SetupScenarioSide(EDuelOwner::Opponent, Scenario, OutError))
	{
		bStarted = false;
		bScenarioActive = false;
		return false;
	}

	// Resolve ante UIDs against the fixed decks.
	if (AnteState.bEnabled)
	{
		for (const FDuelCard& Card : Player.Deck)
		{
			if (Card.Data.Id == AnteState.PlayerCardId)
			{
				AnteState.PlayerCardUid = Card.Uid;
				break;
			}
		}
		for (const FDuelCard& Card : Opponent.Deck)
		{
			if (Card.Data.Id == AnteState.OpponentCardId)
			{
				AnteState.OpponentCardUid = Card.Uid;
				break;
			}
		}
	}

	FirstSide = Scenario.bPlayerGoesFirst ? EDuelOwner::Player : EDuelOwner::Opponent;
	if (!Scenario.bDrawOnFirstTurn)
	{
		SideRef(FirstSide).SkipDraws = 1;
	}
	if (EffectRuntime)
	{
		EffectRuntime->OnDuelStart();
	}
	Log(FString::Printf(TEXT("%s begins. %s"), Scenario.Name.IsEmpty() ? TEXT("The duel") : *Scenario.Name,
		Scenario.TurnLimit > 0 ? *FString::Printf(TEXT("Turn limit: %d."), Scenario.TurnLimit) : TEXT("")), TEXT("turn"));
	StartTurn(FirstSide);
	if (!bWinnerSet)
	{
		// A scenario that starts a duelist at 0 LP (or with an empty deck that
		// StartTurn already caught) must not present an active board.
		CheckWinner();
	}
	QueueOpponentFirstTurn();
	return true;
}

int32 FDuelEngine::GetScenarioTurnsRemaining() const
{
	const int32 Limit = GetTurnLimit();
	return Limit > 0 ? FMath::Max(0, Limit - ScenarioPlayerTurns) : 0;
}

void FDuelEngine::SetDuelLimits(int32 MaxPlayerTurns, float MaxSeconds)
{
	DuelTurnLimit = FMath::Max(0, MaxPlayerTurns);
	DuelTimeLimitSeconds = FMath::Max(0.f, MaxSeconds);
}

bool FDuelEngine::CheckScenarioTimeout(float ElapsedSeconds)
{
	if (bWinnerSet)
	{
		return false;
	}
	ScenarioElapsedSeconds = FMath::Max(ScenarioElapsedSeconds, ElapsedSeconds);
	if (!bScenarioActive)
	{
		if (DuelTimeLimitSeconds > 0.f && ScenarioElapsedSeconds > DuelTimeLimitSeconds)
		{
			EndDuelOnLifePoints(TEXT("The time limit was reached."));
			return true;
		}
		return false;
	}
	if (ActiveScenario.TimeLimitSeconds > 0.f && ScenarioElapsedSeconds > ActiveScenario.TimeLimitSeconds)
	{
		EndDuel(EDuelOwner::Opponent, TEXT("The time limit was reached."));
		return true;
	}
	return false;
}

bool FDuelEngine::IsScenarioObjectiveComplete() const
{
	if (!bScenarioActive || !ActiveScenario.HasObjective())
	{
		return false;
	}
	const FDuelScenario& S = ActiveScenario;
	if (S.RequiredBattleDamage > 0 && ResultStats.BattleDamageDealt < S.RequiredBattleDamage) return false;
	if (S.RequiredMonstersDestroyed > 0 && ResultStats.MonstersDestroyedByBattle < S.RequiredMonstersDestroyed) return false;
	if (S.RequiredFusionSummons > 0 && ResultStats.FusionSummons < S.RequiredFusionSummons) return false;
	if (S.RequiredRitualSummons > 0 && ResultStats.RitualSummons < S.RequiredRitualSummons) return false;
	if (S.RequiredSpecialSummons > 0 && ResultStats.SpecialSummons < S.RequiredSpecialSummons) return false;
	if (S.RequiredSpellsActivated > 0 && ResultStats.SpellsActivated < S.RequiredSpellsActivated) return false;
	if (S.RequiredTrapsActivated > 0 && ResultStats.TrapsActivated < S.RequiredTrapsActivated) return false;
	return true;
}

void FDuelEngine::CheckScenarioCompletion()
{
	if (!bScenarioActive || bWinnerSet || bScenarioObjectiveComplete)
	{
		return;
	}
	if (IsScenarioObjectiveComplete())
	{
		bScenarioObjectiveComplete = true;
		EndDuel(EDuelOwner::Player, TEXT("The scenario objective was completed."));
	}
}

void FDuelEngine::Surrender()
{
	if (!bWinnerSet)
	{
		EndDuel(EDuelOwner::Opponent, TEXT("You surrendered."));
	}
}

// ---------------------------------------------------------------------------
// Ante
// ---------------------------------------------------------------------------

void FDuelEngine::ConfigureAnte(bool bEnabled, int32 InPlayerCardId, int32 InOpponentCardId)
{
	AnteState = FDuelAnteState();
	AnteState.bEnabled = bEnabled;
	if (bEnabled)
	{
		AnteState.PlayerCardId = InPlayerCardId;
		AnteState.OpponentCardId = InOpponentCardId;
		AnteState.bPlayerSelected = InPlayerCardId > 0;
		AnteState.bOpponentSelected = InOpponentCardId > 0;
	}
}

bool FDuelEngine::IsCardInSideDeck(EDuelOwner Side, int32 CardId) const
{
	for (const FDuelCard& Card : SideRef(Side).Deck)
	{
		if (Card.Data.Id == CardId)
		{
			return true;
		}
	}
	return false;
}

bool FDuelEngine::SelectAnteCard(EDuelOwner Side, int32 CardId, FString& OutError)
{
	if (!AnteState.bEnabled)
	{
		OutError = TEXT("Ante is not enabled for this duel.");
		return false;
	}
	if (CardId <= 0)
	{
		OutError = TEXT("Choose a valid card to ante.");
		return false;
	}
	if (Database && !Database->FindCard(CardId))
	{
		OutError = FString::Printf(TEXT("Card %d does not exist."), CardId);
		return false;
	}

	int32 FoundUid = 0;
	for (const FDuelCard& Card : SideRef(Side).Deck)
	{
		if (Card.Data.Id == CardId)
		{
			FoundUid = Card.Uid;
			break;
		}
	}
	if (bStarted && FoundUid == 0)
	{
		OutError = FString::Printf(TEXT("Card %d is not in that duelist's Deck."), CardId);
		return false;
	}

	if (Side == EDuelOwner::Player)
	{
		AnteState.PlayerCardId = CardId;
		AnteState.PlayerCardUid = FoundUid;
		AnteState.bPlayerSelected = true;
	}
	else
	{
		AnteState.OpponentCardId = CardId;
		AnteState.OpponentCardUid = FoundUid;
		AnteState.bOpponentSelected = true;
	}
	return true;
}

bool FDuelEngine::FinalizeAnteSelection(FString& OutError)
{
	if (!AnteState.bEnabled)
	{
		OutError = TEXT("Ante is not enabled for this duel.");
		return false;
	}
	if (!AnteState.bPlayerSelected || !AnteState.bOpponentSelected)
	{
		OutError = TEXT("Both duelists must select an ante card.");
		return false;
	}
	return true;
}

void FDuelEngine::ResolveAnteOnDuelEnd()
{
	if (!AnteState.bEnabled)
	{
		return;
	}
	if (!bStarted || TurnNumber <= 0)
	{
		AnteState.Note = TEXT("Ante was not resolved because the duel did not start.");
		return;
	}
	AnteState.bTransferred = false;
	AnteState.bPlayerWon = false;
	AnteState.WinnerCardId = 0;
	AnteState.LoserCardId = 0;

	if (ResultStats.bDraw)
	{
		AnteState.Note = TEXT("Ante cards were returned because the duel was a draw.");
	}
	else if (AnteState.bPlayerSelected && AnteState.bOpponentSelected)
	{
		const bool bPlayerWon = Winner == EDuelOwner::Player;
		AnteState.bTransferred = true;
		AnteState.bPlayerWon = bPlayerWon;
		AnteState.WinnerCardId = bPlayerWon ? AnteState.OpponentCardId : AnteState.PlayerCardId;
		AnteState.LoserCardId = bPlayerWon ? AnteState.PlayerCardId : AnteState.OpponentCardId;
		AnteState.Note = bPlayerWon
			? FString::Printf(TEXT("You win the ante card %d."), AnteState.WinnerCardId)
			: FString::Printf(TEXT("You lose the ante card %d."), AnteState.LoserCardId);
	}
	else
	{
		AnteState.Note = TEXT("Ante was not transferred because a selection was missing.");
	}
	if (AnteResultHook)
	{
		AnteResultHook(AnteState);
	}
}

// ---------------------------------------------------------------------------
// Result statistics
// ---------------------------------------------------------------------------

void FDuelEngine::FinalizeResultStats()
{
	ResultStats.Turns = TurnNumber;
	ResultStats.PlayerLp = Player.LP;
	ResultStats.OpponentLp = Opponent.LP;
	ResultStats.bPlayerWon = bWinnerSet && !bDraw && Winner == EDuelOwner::Player;
	ResultStats.bDraw = bWinnerSet && bDraw;
	ResultStats.OpponentId = OpponentCharacterId;
	ResultStats.bWentSecond = FirstSide == EDuelOwner::Opponent;
}
