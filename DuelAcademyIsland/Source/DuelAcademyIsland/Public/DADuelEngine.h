#pragma once

#include "CoreMinimal.h"
#include "DACardRecords.h"
#include "DADuelRules.h"
#include "Templates/UniquePtr.h"

class UCardDatabaseSubsystem;
class FDAEffectRuntime;

enum class EDuelPhase : uint8
{
	Main1,
	Battle,
	Main2,
	Over
};

enum class EDuelPosition : uint8
{
	Attack,
	Defense
};

enum class EDuelAction : uint8
{
	None,
	NormalSummon,
	TributeSummon,
	SetMonster,
	SpecialSummon,
	ActivateSpell,
	SetSpellTrap,
	FlipSummon,
	ChangePosition,
	ActivateEffect,
	ActivateTrap,
	ContactFusion
};

struct FDuelActionInfo
{
	EDuelAction Action = EDuelAction::None;
	FString Label;
	int32 TributeCount = 0;
};

struct FDuelCard
{
	int32 Uid = 0;
	FCardRecord Data;
	EDuelOwner Owner = EDuelOwner::Player;
	EDuelOwner Controller = EDuelOwner::Player;

	bool bExtra = false;
	bool bFaceUp = true;
	EDuelPosition Position = EDuelPosition::Attack;
	bool bHasAttacked = false;
	int32 AttacksUsed = 0;
	int32 ExtraAttacks = 0;
	int32 SummonedTurn = -1;
	int32 PositionChangedTurn = -1;
	int32 SetTurn = -1;
	int32 EffectUsedTurn = -1;
	bool bSpecialSummoned = false;
	int32 EquippedToUid = 0;
	int32 TiedToUid = 0;
	int32 Counters = 0;
	/** ATK gained for as long as the card stays on the field (Power Bond). */
	int32 AtkBonus = 0;
	/** The zone the card was in before it last moved. */
	EDuelZone LastZone = EDuelZone::None;
	/** A Token exists only on the field: it vanishes when it leaves. */
	bool bToken = false;
	bool bNoTributeSummon = false;
	/** Damage to the controller when the Token is destroyed (Ojama Trio). */
	int32 TokenDamage = 0;
	int32 TokenBattleDamage = 0;
	/** Attributes the card has besides its own (Elemental Mistress Doriado). */
	TArray<FString> ExtraAttributes;
	/** The printed Type and Attribute while an effect replaces them; empty otherwise. */
	FString PrintedType;
	FString PrintedAttribute;
	/** Data differs from the printed card until it leaves the field (Trap Monsters, UFOroid Fighter). */
	bool bAlteredData = false;
	/** This card can never declare an attack (Metal Reflect Slime, Tricky Token). */
	bool bCannotAttack = false;
	/** The card whose effect last Special Summoned this monster ("restored with Monster Reborn"). */
	FString SummonedBy;
	/** The turn this monster was destroyed by battle, while it lies in the Graveyard. */
	int32 BattleDestroyedTurn = -1;
	/** Sent to the Graveyard as Fusion Material (Supply). */
	bool bFusionMaterial = false;
	/** Left the field under "removed from the field, it is removed from play" (Dark Magician of Chaos). */
	bool bBanishOnLeave = false;

	/** An Attribute given by an effect replaces every other one. */
	bool HasAttribute(const FString& Attribute) const
	{
		return Data.Attribute == Attribute || (PrintedAttribute.IsEmpty() && ExtraAttributes.Contains(Attribute));
	}
	void RestoreIdentity()
	{
		if (!PrintedType.IsEmpty()) Data.MonsterType = PrintedType;
		if (!PrintedAttribute.IsEmpty()) Data.Attribute = PrintedAttribute;
		PrintedType.Empty();
		PrintedAttribute.Empty();
	}

	bool IsValid() const { return Uid > 0; }
	bool IsMonster() const { return Data.CardType.Contains(TEXT("Monster")); }
	bool IsSpell() const { return Data.CardType == TEXT("Spell"); }
	bool IsTrap() const { return Data.CardType == TEXT("Trap"); }
	bool IsFusion() const { return Data.CardType.Contains(TEXT("Fusion")); }
	bool IsRitual() const { return Data.CardType.Contains(TEXT("Ritual")); }
};

struct FDuelTokenSpec
{
	FString Name;
	FString MonsterType;
	FString Attribute;
	int32 Level = 1;
	int32 Atk = 0;
	int32 Def = 0;
	int32 DestroyDamage = 0;
	/** Damage to the controller's opponent when battle destroys the Token (Cobra Jar). */
	int32 BattleDamage = 0;
	EDuelPosition Position = EDuelPosition::Defense;
	bool bNoTributeSummon = false;
	bool bCannotAttack = false;
};

struct FDuelSide
{
	EDuelOwner Owner = EDuelOwner::Player;
	FString Name;
	int32 LP = 8000;
	TArray<FDuelCard> Deck;
	TArray<FDuelCard> Hand;
	TArray<FDuelCard> Graveyard;
	TArray<FDuelCard> Banished;
	TArray<FDuelCard> Extra;
	TArray<FDuelCard> Monsters;
	TArray<FDuelCard> Spells;
	FDuelCard Field;
	bool bNormalSummoned = false;
	bool bBattleDamageZeroThisTurn = false;
	/** Draw Phases this side still has to skip. */
	int32 SkipDraws = 0;
	/** Hino-Kagu-Tsuchi: the hand is discarded before the next draw. */
	bool bDiscardHandNextDraw = false;
	/** Damage this side takes in its own End Phase (Power Bond). */
	int32 EndPhaseDamage = 0;
	/** Battle Phases this side still has to skip. */
	int32 SkipBattles = 0;
	/** Turns left until this side wins (Final Countdown), 0 when not running. */
	int32 WinCountdown = 0;
	/** Kuriboh: the battle damage of the current attack becomes 0. */
	bool bAttackDamageZero = false;
	/** Whole turns and Standby Phases this side still has to skip (Gamble, Solomon's Lawbook). */
	int32 SkipTurns = 0;
	int32 SkipStandbys = 0;
	/** The turn in which this side cannot Summon or Set monsters (Non Aggression Area). */
	int32 SummonLockTurn = -1;
	/** The turn in which this side last Normal, Flip or Special Summoned (Scapegoat). */
	int32 LastSummonTurn = -1;
	/** Direct damage this side's last attack did, until something else happens (Sebek's Blessing). */
	int32 DirectDamageDealt = 0;
	/** Battle damage this side took from the last attack (Inferno Tempest). */
	int32 BattleDamageTaken = 0;
	/** Per Monster Zone: the face-up card that keeps it closed, or 0. */
	TArray<int32> ZoneLocks;
};

struct FDuelLogEntry
{
	int32 Turn = 0;
	EDuelOwner Side = EDuelOwner::Player;
	FString Tone;
	FString Message;
};

/** Structured presentation events. The rules engine resolves synchronously;
 *  the HUD replays these events with card flights, impacts and portraits. */
enum class EDuelVisualEventType : uint8
{
	TurnStart,
	PhaseChange,
	Draw,
	Summon,
	SetCard,
	Spell,
	Trap,
	Attack,
	Damage,
	Heal,
	Destroy,
	Effect,
	Win,
	Discard,
	Banish,
	Search,
	Mill,
	Return,
	Position,
	Fusion,
	Ritual,
	Cost,
	Counter
};

struct FDuelVisualEvent
{
	EDuelVisualEventType Type = EDuelVisualEventType::Effect;
	EDuelOwner Side = EDuelOwner::Player;
	int32 CardUid = 0;
	int32 CardId = 0;
	int32 TargetUid = 0;
	int32 TargetCardId = 0;
	int32 Amount = 0;
	int32 Zone = INDEX_NONE;
	int32 TargetZone = INDEX_NONE;
	bool bFaceDown = false;
	bool bDirect = false;
	FString Text;
};

/**
 * Optional target fields for FDuelEngine::EmitVisual (D6).  Attacker-style
 * events need the target card and both zones; passing them through EmitVisual
 * keeps every event on the capped VisualEvents retention path.
 */
struct FDuelVisualEventTargetInfo
{
	int32 TargetUid = 0;
	int32 TargetCardId = 0;
	int32 TargetZone = INDEX_NONE;
	int32 Zone = INDEX_NONE;
	bool bDirect = false;
};

struct FDuelAttackTarget
{
	int32 Uid = 0;
	bool bDirect = false;
	FString Label;
};

/**
 * Deterministic, DOM-free rules engine for the first native UE5 duel pass.
 * Mirrors the Three.js reference engine's main rules while keeping the
 * presentation layer out of the simulation.  All mutations are synchronous and
 * validated so the HUD can call the engine directly from click handlers.
 */
class DUELACADEMYISLAND_API FDuelEngine
{
public:
	FDuelEngine(UCardDatabaseSubsystem* InDatabase, int32 InSeed = 20261025);
	~FDuelEngine();

	void Start(const FString& PlayerDeckId, const FString& OpponentDeckId = TEXT("jaden"),
		const FString& OpponentName = TEXT("Jaden Yuki"), const FString& OpponentCharacterId = TEXT("jaden"));
	/** Call before Start().  The default keeps the player first. */
	void SetFirstTurn(EDuelFirstTurn InFirstTurn) { FirstTurn = InFirstTurn; }
	/** The duelist who took (or takes) turn 1. */
	EDuelOwner GetFirstSide() const { return FirstSide; }
	/** The duelist who goes first cannot attack on turn 1; scenarios have no such turn. */
	bool IsBattlePhaseAllowed() const;

	bool IsStarted() const { return bStarted; }
	bool IsOver() const { return bWinnerSet; }
	/** True when the duel has finished, including a draw. Use IsDraw() to distinguish. */
	bool HasWinner() const { return bWinnerSet; }
	/**
	 * True when the duel ended without a winner (double KO or a simultaneous
	 * deck-out).  HasWinner()/IsOver() still report the duel as finished; only
	 * this query distinguishes a draw from a win or loss.  Winner is not
	 * meaningful when this returns true.
	 */
	bool IsDraw() const { return bDraw; }
	/** Only meaningful when !IsDraw(); a draw keeps the legacy opponent value. */
	EDuelOwner GetWinner() const { return Winner; }
	/**
	 * Explicit winner query: returns false while the duel is unfinished or was
	 * drawn, and only then writes a meaningful side to OutWinner.  New callers
	 * should prefer this over GetWinner(), which cannot report "no winner".
	 */
	bool TryGetWinner(EDuelOwner& OutWinner) const
	{
		if (!bWinnerSet || bDraw)
		{
			return false;
		}
		OutWinner = Winner;
		return true;
	}
	FString GetWinnerName() const;
	EDuelOwner GetActiveSide() const { return ActiveSide; }
	EDuelPhase GetPhase() const { return Phase; }
	FString GetPhaseLabel() const;
	int32 GetTurnNumber() const { return TurnNumber; }
	bool IsPlayerTurn() const { return ActiveSide == EDuelOwner::Player && !bWinnerSet; }
	bool IsAwaitingDiscard() const { return bAwaitingDiscard; }
	bool IsAwaitingAi() const { return bAiTurnPending; }
	int32 GetDiscardCount() const;
	FString GetLastAiMessage() const { return LastAiMessage; }

	const FDuelSide& GetSide(EDuelOwner Side) const;
	FDuelSide& GetSideMutable(EDuelOwner Side);
	const TArray<FDuelLogEntry>& GetLog() const { return LogEntries; }
	const TArray<FDuelVisualEvent>& GetVisualEvents() const { return VisualEvents; }
	void ConsumeVisualEvents(TArray<FDuelVisualEvent>& OutEvents);
	const FString& GetPlayerDeckId() const { return PlayerDeckId; }
	const FString& GetOpponentDeckId() const { return OpponentDeckId; }
	const FString& GetOpponentName() const { return OpponentDisplayName; }
	const FString& GetOpponentCharacterId() const { return OpponentCharacterId; }
	FDAEffectRuntime* GetEffectRuntime() const { return EffectRuntime.Get(); }

	FDuelCard* FindCard(int32 Uid);
	const FDuelCard* FindCard(int32 Uid) const;
	FDuelCard* FindMonster(int32 Uid);
	const FDuelCard* FindMonster(int32 Uid) const;
	FDuelCard* FindSpellTrap(int32 Uid);
	const FDuelCard* FindSpellTrap(int32 Uid) const;

	int32 GetAtk(const FDuelCard& Card) const;
	int32 GetDef(const FDuelCard& Card) const;
	int32 GetBattleAtk(const FDuelCard& Card, const FDuelCard* Target) const;
	int32 GetEffectiveLevel(const FDuelCard& Card) const;
	int32 GetTributeCount(const FDuelCard& Card) const;
	/** The most cards a hand may hold at the end of the turn. */
	int32 GetHandLimit(EDuelOwner Side) const;
	/** Battle damage after an Equip Spell that sets it to a fixed amount. */
	int32 ReplaceBattleDamage(int32 Amount, int32 SourceUid, EDuelOwner Receiver) const;
	bool HasUmi(EDuelOwner Side) const;
	/** Ground Collapse / Ojama King: nothing can be placed in this Monster Zone. */
	bool IsZoneLocked(EDuelOwner Side, int32 Zone) const;
	void LockZone(EDuelOwner Side, int32 Zone, int32 SourceUid);
	/** Mask of Restrict: nobody can Tribute anything. */
	bool IsTributeLocked() const;
	/** This side's hand has to be shown to the other duelist. */
	bool IsHandRevealed(EDuelOwner Side) const;
	/** Light of Intervention: monsters are Set face-up. */
	bool MustSetFaceUp() const;
	/** The card was Set this turn and has to wait for the next one; a Spell that is no Quick-Play never does. */
	bool IsSetTooRecently(const FDuelCard& Card) const;

	TArray<FDuelActionInfo> GetHandActions(int32 Uid);
	TArray<FDuelActionInfo> GetMonsterActions(int32 Uid);
	TArray<FDuelActionInfo> GetSpellTrapActions(int32 Uid);
	TArray<FDuelAttackTarget> GetAttackTargets(int32 AttackerUid) const;
	bool CanNormalSummon(const FDuelCard& Card, TArray<int32>* OutTributeUids = nullptr);
	/** Whether this side may still Normal Summon, or Set, a monster this turn. */
	bool CanPlaceFromHand(EDuelOwner Side, bool bSet) const;
	int32 GetRequiredTributes(int32 HandUid) const;

	bool NormalSummon(int32 Uid, const TArray<int32>& TributeUids, bool bSet, FString& OutError);
	bool SpecialSummon(int32 Uid, FString& OutError);
	bool ActivateSpell(int32 Uid, FString& OutError);
	bool SetSpellTrap(int32 Uid, FString& OutError);
	bool ActivateSetTrap(int32 Uid, FString& OutError);
	/** Quick-Play support: activate from hand during Main/Battle, or from a Set card. */
	bool ActivateQuickPlayFromHand(int32 Uid, FString& OutError);
	bool ActivateSetSpell(int32 Uid, FString& OutError);
	bool FlipSummon(int32 Uid, FString& OutError);
	bool ChangePosition(int32 Uid, FString& OutError);
	bool ActivateMonsterEffect(int32 Uid, FString& OutError);
	/** Uses a face-up Field Spell that offers an action (Fusion Gate). */
	bool ActivateFieldEffect(int32 Uid, FString& OutError);
	/** Fuses by banishing the materials from the field (XYZ-Dragon Cannon). */
	bool ContactFusion(int32 MaterialUid, FString& OutError);
	bool Attack(int32 AttackerUid, int32 TargetUid, FString& OutError);
	bool ExecuteAttack(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid, FString& OutError);

	void EnterBattlePhase();
	void EndBattlePhase();
	void EndTurn();
	bool DiscardFromHand(int32 Uid, FString& OutError);
	void RunOpponentTurn();

	int32 GetCardArtId(const FDuelCard& Card) const { return Card.Data.Id; }

	/** Debug/self-test helper: simulate a complete AI-vs-AI duel. */
	static FString RunSelfTest(UCardDatabaseSubsystem* Database, int32 Iterations);
	/** Test helper: the AI plays both seats.  1 = the player's seat won, -1 = the opponent's, 0 = undecided. */
	static int32 PlayAiDuel(UCardDatabaseSubsystem* Database, const FDuelScenario& Setup,
		const FDuelAiProfile& PlayerSeat, const FDuelAiProfile& OpponentSeat);
	/**
	 * Self-test helper: Games interactive duels with response windows on.
	 * The player side plays random legal actions through the public API and
	 * answers every question at random; the summary ends in RESULT PASS when
	 * no opponent turn stalls and every state invariant holds.  With
	 * bRandomDecks both decks are drawn from the whole card pool, so every
	 * scripted card meets every other one sooner or later.
	 */
	static FString RunInteractiveSelfTest(UCardDatabaseSubsystem* Database, int32 Games, bool bRandomDecks = false,
		TFunction<void(int32 Game, FRandomStream& Rng, FDuelScenario& Setup)> Deal = nullptr, TFunction<void(const FDuelEngine& Duel)> OnFinished = nullptr);

	// -----------------------------------------------------------------------
	// Choices / targeting (additive; no pending choice means legacy auto-play)
	// -----------------------------------------------------------------------

	bool HasPendingChoice() const { return PendingChoices.Num() > 0; }
	bool HasPendingChoiceFor(EDuelOwner Side) const;
	const FDuelChoiceRequest* GetPendingChoice() const;
	const TArray<FDuelChoiceRequest>& GetPendingChoices() const { return PendingChoices; }

	/** Queue a question.  RequestId is assigned when <= 0.  Returns the id. */
	int32 RequestChoice(const FDuelChoiceRequest& Request,
		TFunction<void(const FDuelChoiceRequest&, const TArray<int32>&)> OnResolved = nullptr);
	bool AnswerChoice(int32 RequestId, const TArray<int32>& OptionIds, FString& OutError);
	bool AutoAnswerPendingChoice(FString* OutError = nullptr);
	bool CancelChoice(int32 RequestId, FString& OutError);
	void ClearPendingChoices();

	/** Convenience wrapper for "you may activate this optional effect" prompts. */
	int32 RequestOptionalTrigger(const FDuelCard& SourceCard, const FString& Prompt, bool bDefaultYes,
		TFunction<void(bool)> OnResolved = nullptr);

	/** AI-side choices are answered at RequestChoice time while this is true. */
	void SetAutoAnswerAiChoices(bool bEnable) { bAutoAnswerAiChoices = bEnable; }
	bool GetAutoAnswerAiChoices() const { return bAutoAnswerAiChoices; }
	void SetAutoAnswerAllChoices(bool bEnable) { bAutoAnswerAllChoices = bEnable; }

	// -----------------------------------------------------------------------
	// Chain stack
	// -----------------------------------------------------------------------

	bool IsChainOpen() const { return ChainLinks.Num() > 0; }
	const TArray<FDuelChainLink>& GetChainLinks() const { return ChainLinks; }
	const TArray<FDuelChainLink>& GetLastResolvedChain() const { return LastResolvedChain; }
	const TArray<int32>& GetResolvedChainOrder() const { return ResolvedChainOrder; }
	bool CanAddChainLink(EDuelSpellSpeed Speed, FString* OutReason = nullptr) const;

	/** Start a chain / add a response.  Returns the 1-based link number, 0 on failure. */
	int32 StartChain(const FDuelChainLink& Link, FString& OutError);
	int32 AddChainLink(const FDuelChainLink& Link, FString& OutError);
	bool NegateChainLink(int32 ChainLinkNumber, FString& OutError);
	int32 ResolveChain(FString& OutError);
	void ClearChain();
	EDuelSpellSpeed GetSpellSpeed(const FDuelCard& Card) const;

	/** A05 hook for EffectId != 0 links.  Card effects (EffectId == 0) use the legacy resolver. */
	void SetChainEffectResolver(TFunction<void(const FDuelChainLink&)> InResolver) { ChainEffectResolver = MoveTemp(InResolver); }
	void SetEnforceChainSpellSpeeds(bool bEnable) { bEnforceChainSpellSpeeds = bEnable; }
	bool IsEnforcingChainSpellSpeeds() const { return bEnforceChainSpellSpeeds; }

	// -----------------------------------------------------------------------
	// Activation windows / timing
	// -----------------------------------------------------------------------

	EDuelTimingWindow GetCurrentTimingWindow() const;
	EDuelActivationMode GetActivationMode(const FDuelCard& Card) const;
	bool IsAutomaticActivation(const FDuelCard& Card) const { return GetActivationMode(Card) == EDuelActivationMode::Automatic; }
	FDuelActivationRule GetActivationRule(const FDuelCard& Card) const { return ResolveActivationRule(Card); }
	FDuelActivationRule ResolveActivationRule(const FDuelCard& Card) const;
	bool IsActivationLegal(const FDuelCard& Card, EDuelTimingWindow Window, FString* OutReason = nullptr) const;
	void SetActivationRule(int32 CardId, const FDuelActivationRule& Rule) { ActivationRules.Add(CardId, Rule); }
	void SetActivationMode(const FDuelCard& Card, EDuelActivationMode Mode)
	{
		FDuelActivationRule Rule = ResolveActivationRule(Card);
		Rule.Mode = Mode;
		ActivationRules.Add(Card.Data.Id, Rule);
	}
	void ClearActivationRules() { ActivationRules.Reset(); }
	void SetEnforceActivationTiming(bool bEnable) { bEnforceActivationTiming = bEnable; }
	bool IsEnforcingActivationTiming() const { return bEnforceActivationTiming; }

	/** Compatibility flag: true keeps the shipped automatic Trap behaviour. */
	void SetLegacyAutomaticTraps(bool bEnable) { bLegacyAutomaticTraps = bEnable; }
	bool AreLegacyAutomaticTrapsEnabled() const { return bLegacyAutomaticTraps; }

	/** Activate a Counter Trap as a chain response.  Scaffolding for A05/A09. */
	bool ActivateCounterTrapResponse(int32 TrapUid, int32 TargetChainLinkNumber, FString& OutError);

	// -----------------------------------------------------------------------
	// Player response windows
	//
	// When enabled (the default for interactive duels) the player's Set Traps
	// and Quick-Play Spells never fire on an AI heuristic.  Whenever the
	// opponent declares an attack, summons, activates a Spell/Trap, enters the
	// Battle Phase or reaches the End Phase and the player holds a card that
	// could legally respond, the engine queues an EDuelChoiceType::ChainResponse
	// question and suspends the opponent's turn until it is answered.  The
	// legacy automatic behaviour remains in force when the windows are turned
	// off or when every choice is auto-answered (self-tests, puzzle replays).
	// -----------------------------------------------------------------------

	void SetPlayerResponseWindows(bool bEnable) { bPlayerResponseWindows = bEnable; }
	bool ArePlayerResponseWindowsEnabled() const { return bPlayerResponseWindows; }
	/** True when the player is asked instead of the legacy automatic Trap logic. */
	bool UsesPlayerResponseWindows() const { return bPlayerResponseWindows && !bAutoAnswerAllChoices; }
	/** True while the opponent's turn is paused behind a player question. */
	bool IsOpponentTurnSuspended() const { return bAiTurnPending && AiTurnStage != EAiTurnStage::Idle; }
	/** Choice option ids used by response windows. */
	static constexpr int32 ResponsePassOptionId = 1000;
	static constexpr int32 ResponsePassTurnOptionId = 1001;

	// -----------------------------------------------------------------------
	// Deck validation / banned list
	// -----------------------------------------------------------------------

	FDuelDeckValidationResult ValidateDeck(const TArray<int32>& Main, const TArray<int32>& Extra) const;
	const FDuelBannedListRuleset& GetBannedList() const { return BannedList; }
	void SetBannedList(const FDuelBannedListRuleset& InRuleset) { BannedList = InRuleset; }
	bool LoadBannedListFromJson(const FString& JsonText, FString& OutError);
	bool LoadBannedListFromFile(const FString& FilePath, FString& OutError);
	/** Loads Content/Data/Rules/banned_limited.json (A06's provisional file). */
	bool LoadDefaultBannedList(FString& OutError);

	// -----------------------------------------------------------------------
	// Scenario / puzzle / exam setup
	// -----------------------------------------------------------------------

	bool StartScenario(const FDuelScenario& Scenario, FString& OutError);
	bool IsScenarioActive() const { return bScenarioActive; }
	const FDuelScenario& GetActiveScenario() const { return ActiveScenario; }
	int32 GetScenarioPlayerTurnsTaken() const { return ScenarioPlayerTurns; }
	int32 GetScenarioTurnsRemaining() const;
	/** Player turns the duel allows; 0 when it has no turn limit. */
	int32 GetTurnLimit() const { return bScenarioActive ? ActiveScenario.TurnLimit : DuelTurnLimit; }
	float GetTimeLimit() const { return bScenarioActive ? ActiveScenario.TimeLimitSeconds : DuelTimeLimitSeconds; }
	float GetScenarioElapsedSeconds() const { return ScenarioElapsedSeconds; }
	bool CheckScenarioTimeout(float ElapsedSeconds);
	/**
	 * Limits an ordinary duel to MaxPlayerTurns of the player's turns and
	 * MaxSeconds (0 = no limit).  When a limit runs out the duelist with more
	 * Life Points wins and equal Life Points are a draw.  Call after Start.
	 */
	void SetDuelLimits(int32 MaxPlayerTurns, float MaxSeconds);
	bool IsScenarioObjectiveComplete() const;
	void Surrender();

	// -----------------------------------------------------------------------
	// Ante
	// -----------------------------------------------------------------------

	void ConfigureAnte(bool bEnabled, int32 InPlayerCardId = 0, int32 InOpponentCardId = 0);
	const FDuelAnteState& GetAnteState() const { return AnteState; }
	bool SelectAnteCard(EDuelOwner Side, int32 CardId, FString& OutError);
	bool FinalizeAnteSelection(FString& OutError);
	void SetAnteResultHook(TFunction<void(const FDuelAnteState&)> InHook) { AnteResultHook = MoveTemp(InHook); }

	// -----------------------------------------------------------------------
	// Result statistics (A02 / A07 contract)
	// -----------------------------------------------------------------------

	const FDuelResultStats& GetResultStats() const { return ResultStats; }
	void ResetResultStats() { ResultStats.Reset(); }
	/** Mark story/exam/ante mode; call after Start/StartScenario. */
	void SetDuelMode(const FString& InMode) { ResultStats.Mode = InMode; }

	/** How the AI plays Side.  Kept across Start/StartScenario. */
	void SetAiProfile(EDuelOwner Side, const FDuelAiProfile& Profile);
	const FDuelAiProfile& GetAiProfile(EDuelOwner Side) const { return AiProfile(Side); }

	/** Debug helper used by the -DADuelResultWin / -DADuelResultLoss screenshots. */
	void DebugFinishDuel(bool bPlayerWins);

private:
	friend class FDAEffectRuntime;

	// ---- shared reset / rules plumbing ----
	void ResetDuelState();
	void ResetTransientRulesState();
	void FinalizeResultStats();
	void ResolveAnteOnDuelEnd();
	bool BuildAutoChoiceAnswer(const FDuelChoiceRequest& Request, TArray<int32>& OutOptionIds) const;
	void InvokeChoiceResolver(int32 RequestId, const FDuelChoiceRequest& Request, const TArray<int32>& OptionIds);
	void FlushPendingActivationCleanup();
	bool IsChoiceAnswerValid(const FDuelChoiceRequest& Request, const TArray<int32>& OptionIds, FString& OutError) const;
	bool IsAutomaticTrapTimingAllowed(const FDuelCard& Card, EDuelTimingWindow Window) const;
	void ExecuteChainLinkCard(FDuelChainLink& Link);
	void CleanupResolvedChainCard(int32 CardUid);
	bool SetupScenarioSide(EDuelOwner Side, const FDuelScenario& Scenario, FString& OutError);
	void CheckScenarioCompletion();
	bool IsCardInSideDeck(EDuelOwner Side, int32 CardId) const;

	// ---- player response windows / resumable opponent turn ----
	enum class EResponseKind : uint8
	{
		LegacyAttackTrap,
		LegacySummonTrap,
		CounterSpell,
		CounterTrap,
		DeferredScript,
		KuribohLv10,
		KuribohFromHand,
		SetCard,
		HandQuickPlay
	};
	struct FResponseCandidate
	{
		EResponseKind Kind = EResponseKind::SetCard;
		int32 CardUid = 0;
		/** Index into the effect runtime's deferred-response list (DeferredScript only). */
		int32 DeferredIndex = INDEX_NONE;
		FString Label;
	};
	/**
	 * Queues a ChainResponse question for the player.  Returns false (and
	 * queues nothing) when Candidates is empty.  OnAnswer receives the chosen
	 * candidate, or nullptr when the player passed.
	 */
	bool OpenPlayerResponseWindow(EDuelTimingWindow Window, const FString& Prompt, int32 SourceUid,
		const TArray<FResponseCandidate>& Candidates, TFunction<void(const FResponseCandidate*)> OnAnswer);
	/** Adds every Set card the player could activate generically in Window. */
	void CollectSetCardResponses(EDuelTimingWindow Window, TArray<FResponseCandidate>& OutCandidates, int32 ExcludeUid = 0);
	/** Adds the effect runtime's deferred event-triggered player Traps. */
	void CollectDeferredScriptResponses(TArray<FResponseCandidate>& OutCandidates);
	/** Where a card is and what the player may know about it, as an option in a question. */
	FString DescribeChoiceCard(const FDuelCard& Card) const;
	FString DescribeResponseCard(const FDuelCard& Card) const;
	bool IsPlayerPassingThisTurn() const { return PlayerPassTurn == TurnNumber; }
	/** Runs Fn now, or once no player question is pending any more. */
	void ContinueAfterPlayerChoices(TFunction<void()> Fn);
	void RunDeferredContinuations();
	/** Card-specific requirements for activating a Set card (or a hand Quick-Play). */
	bool HasActivationRequirements(const FDuelCard& Card) const;
	bool CanActivateSetCardInWindow(const FDuelCard& Card, EDuelTimingWindow Window) const;
	/** Activates a player's Set card outside the Main Phase action flow. */
	bool ActivatePlayerSetCard(int32 Uid, FString& OutError);
	bool ActivateSetSpellInternal(int32 Uid, FString& OutError);
	/** Activates one chosen response candidate; returns true when it actually activated. */
	bool ActivateResponseCandidate(const FResponseCandidate& Candidate);
	void RevealActivatedTrap(FDuelCard& Trap, EDuelOwner Side);

	bool OpenAttackResponseWindow(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid, bool bDirectAllowed);
	bool CanStillAttackDirectly(const FDuelCard& Attacker) const;
	void ReplayAttack(FDuelCard& Attacker);
	void ContinueAttackAfterResponses(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid, bool bDirectAllowed);
	void ContinueAttackAfterTrap(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid, bool bDirectAllowed,
		int32 TrapUid, bool bNegated, bool bRevealed);
	void DeclareAttack(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid);
	void FinishAttack(EDuelOwner AttackerSide, int32 AttackerUid, int32 TargetUid);
	void ResolveDirectAttack(EDuelOwner AttackerSide, int32 AttackerUid);
	// ---- Damage Step (DADuelEngineDamageStep.cpp) ----
	/** Both duelists may change ATK and DEF until both pass in a row; then Done runs. */
	void RunDamageStepWindow(EDuelOwner Priority, int32 Passes, TFunction<void()> Done);
	bool AiAnswerDamageStep(EDuelOwner Side);
	/** What a battle is worth to Side with these ATK and DEF changes applied. */
	int32 AiBattleOutcome(const FDuelCard& Attacker, const FDuelCard* Target, EDuelOwner Side,
		int32 AttackerAtkChange, int32 TargetAtkChange, int32 TargetDefChange) const;
	/** The gain of the best card Side could play in the Damage Step of this battle; 0 when none helps. */
	int32 AiBestBattleTrick(EDuelOwner Side, const FDuelCard& Attacker, const FDuelCard* Target, int32& OutCardUid) const;
	bool bDamageStepWindow = false;
	bool bDamageStepAnswered = false;
	void ResolveKuribohLv10(EDuelOwner DefenderSide, EDuelOwner AttackerSide);
	void ResetMultiAttackAfterNegation(int32 AttackerUid);
	bool OpenSummonResponseWindow(int32 SummonedUid, bool bNormalSummon);
	void ResolveLegacySummonTrap(int32 TrapUid, int32 SummonedUid, bool bRevealed);
	/** OnDone(bNegated, bRevealed); the player's Seven Tools / chain responses are offered first. */
	void OfferResponsesToOpponentTrap(int32 TrapUid, TFunction<void(bool, bool)> OnDone);
	/** OnDone(bNegated); the player's Magic Jammer / chain responses are offered first. */
	void OfferResponsesToOpponentSpell(int32 SpellUid, TFunction<void(bool)> OnDone);
	// ---- counters (DADuelEngineCounters.cpp) ----
	/** True when Card may negate Activated right now and its cost can be paid. */
	bool CanCounterWith(const FDuelCard& Card, EDuelOwner Side, const FDuelCard& Activated) const;
	/** Every card Side could negate Activated with. */
	TArray<int32> CollectCounterCards(EDuelOwner Side, const FDuelCard& Activated) const;
	void AddCounterCandidates(const FDuelCard& Activated, EResponseKind Kind, TArray<FResponseCandidate>& OutCandidates) const;
	/** Pays for the counter and negates; OnDone(true) once the activation is negated. */
	void ActivateCounterCard(int32 CounterUid, EDuelOwner Side, const FDuelCard& Activated, TFunction<void(bool)> OnDone);
	/** A cost is paid for the activation, so a negated Spell or Trap costs its controller as much as a resolved one. */
	void PayNegatedCosts(const FDuelCard& Activated);
	bool TryCounterCard(EDuelOwner Defender, const FDuelCard* Activated);
	void DiscardKuriboh(EDuelOwner Side);
	bool OpenPhaseResponseWindow(EDuelTimingWindow Window, const FString& Prompt);
	/** Offers leftover deferred event Traps (for example from a nested summon). */
	bool OfferDeferredScriptResponses();
	/** Offers the player's Set Traps that answer what the player's own action just caused. */
	void OfferOwnTurnResponses();
	void FinishActivatedSpell(int32 Uid, EDuelOwner Side, bool bFieldSpell);
	void ResolveActivatedTrap(int32 Uid, EDuelOwner Side);
	void DrainOpponentChoices();

	// ---- player-directed legacy targeting ----
	/** Asks the player (or answers for the AI) to pick from Uids; OnPicked gets the chosen uids. bUpTo: fewer, or none, is fine too. */
	void ChooseCardsFor(EDuelOwner Chooser, const FDuelCard& Source, const FString& Prompt, const TArray<int32>& Uids,
		int32 Count, const TArray<int32>& Defaults, TFunction<void(const TArray<int32>&)> OnPicked, bool bUpTo = false,
		int32 MinCount = INDEX_NONE);
	/** Discards Count cards chosen by Side (the AI keeps its lowest-value heuristic). */
	void DiscardChosen(EDuelOwner Side, const FDuelCard& Source, int32 Count, const FString& Reason,
		TFunction<void()> OnDone, int32 KeepUid = 0);
	TArray<int32> LowestValueHandUids(EDuelOwner Side, int32 Count, int32 KeepUid = 0) const;
	void ReviveFromGraveyard(int32 SpellUid, EDuelOwner Side, int32 TargetUid, const FString& Reason, bool bTieSpell);

	// ---- setup and turn flow ----
	void SetupSide(EDuelOwner Side, const FString& DeckId);
	/**
	 * D-START gate: resolves DeckId through the card database and runs
	 * FDuelEngine::ValidateDeck over its Main/Extra lists.  An unresolvable
	 * deck id reports one error so the caller can fail closed.
	 */
	FDuelDeckValidationResult ValidateSideDeck(const FString& DeckId) const;
	/** Release-gate helper: structural checks shared by the AI smoke test and scenario probes. */
	bool CheckDuelStateInvariants(int32 ExpectedPlayerCards, int32 ExpectedOpponentCards,
		TArray<FString>& OutErrors) const;
	FDuelCard MakeCard(int32 CardId, EDuelOwner Owner, bool bExtra);
	void ShuffleSide(FDuelSide& Side);
	void StartTurn(EDuelOwner Side);
	void QueueOpponentFirstTurn();
	/** "You draw" / "Jaden Yuki draws" for the duel log. */
	FString SideDoes(EDuelOwner Side, const TCHAR* Verb) const;
	void Draw(EDuelOwner Side, int32 Count, bool bSilent = false);
	void FinishPlayerTurn();
	void StartOpponentTurnInternal();
	void EndOpponentTurnInternal();
	void BeginNextTurn();
	void CheckWinner();
	void EndDuel(EDuelOwner WinnerSide, const FString& Reason);
	void EndDuelAsDraw(const FString& Reason);
	/** Ends a limited duel on Life Points. */
	void EndDuelOnLifePoints(const FString& Reason);
	/** Shared end-of-duel cleanup: prompts, deferred activation and chain links. */
	void FinishDuelBookkeeping();

	// ---- state helpers ----
	EDuelOwner Other(EDuelOwner Side) const;
	FDuelSide& SideRef(EDuelOwner Side);
	const FDuelSide& SideRef(EDuelOwner Side) const;
	FString SideName(EDuelOwner Side) const;
	bool IsMainPhase() const;
	bool CanPlayerAct() const;
	/** Normalizes a card before it leaves any zone for Hand/Banish/Deck. */
	void NormalizeOutbound(FDuelCard& Card, bool bFaceUp);
	bool RemoveFromZone(FDuelCard& OutCard, int32 Uid);
	/** Undoes everything that changed what the card is while it was on the field. */
	/** A change of control does not give an altered monster its printed stats back. */
	void KeepAlteredData(FDuelCard& Card, const FDuelCard& Before) const;
	/** Chain Energy: what playing or Setting a card from the hand costs. */
	bool CanAffordHandPlay(EDuelOwner Side) const;
	void PayHandPlayCost(EDuelOwner Side);
	/** Set while a card is discarded as a cost or to the hand limit, not by an effect (Magical Thorn). */
	bool bDiscardIsCost = false;
	/** The side whose card effect is Summoning, or -1. */
	int32 EffectSummoner = -1;
	void AfterMonsterSet(int32 Uid, int32 TributeCount);
	void RunStandbyPhase(EDuelOwner Side);
	/** True when this side has to skip the turn it was about to begin; the turn is counted. */
	bool ConsumeSkippedTurn(EDuelOwner Side);
	/** Monsters destroyed between Begin and End fell at the same time (Theinen the Great Sphinx). */
	void BeginDestroyGroup() { ++DestroyGroupDepth; }
	void EndDestroyGroup();
	void OfferTheinen(EDuelOwner Side);
	/** Divine Wrath: true when the effect of Source waits for, or was settled by, OnDone(bNegated). */
	bool OfferMonsterNegation(const FDuelCard& Source, TFunction<void(bool)> OnDone);
	void AnswerAttackResult();
	void AiAnswerAttackResult();
	int32 DestroyGroupDepth = 0;
	TArray<TPair<EDuelOwner, FString>> DestroyGroupVictims;
	/** The engine's own monster effect is resuming after nobody negated it. */
	bool bMonsterEffectUncontested = false;
	void RestorePrintedData(FDuelCard& Card) const;
	bool PlaceMonster(EDuelOwner Side, FDuelCard Card, bool bFaceUp, EDuelPosition Position, int32 Zone = -1);
	bool PlaceSpellTrap(EDuelOwner Side, FDuelCard Card, bool bFaceUp, bool bFieldZone = false);
	void MoveToGrave(FDuelCard Card, const FString& Reason = FString(), bool bFromField = false);
	/** Places the card without notifying; destruction owns its OnDestroyed event. */
	FDuelCard MoveToGraveRaw(FDuelCard Card);
	void MoveToHand(FDuelCard Card);
	void MoveToBanished(FDuelCard Card);
	void MoveToDeckBottom(FDuelCard Card);
	void MoveToDeckTop(FDuelCard Card);
	void RemoveFromGrave(EDuelOwner Side, int32 Uid);
	void DiscardCard(FDuelCard Card, const FString& Reason = FString());
	void Mill(EDuelOwner Side, int32 Count);
	void BanishTop(EDuelOwner Side, int32 Count);
	int32 EmptyMonsterZone(EDuelOwner Side) const;
	int32 EmptySpellZone(EDuelOwner Side) const;
	int32 CountMonsters(EDuelOwner Side) const;
	/** Monsters that can be offered for a Tribute Summon (some Tokens cannot). */
	int32 CountTributes(EDuelOwner Side) const;
	int32 CountSpells(EDuelOwner Side) const;
	TArray<FDuelCard*> OwnMonsters(EDuelOwner Side);
	TArray<FDuelCard*> FaceUpMonsters(EDuelOwner Side);
	FDuelCard* ChooseMonster(EDuelOwner Side, TFunctionRef<bool(const FDuelCard&)> Predicate, bool bStrongest = true);
	FDuelCard* FindMonsterByName(EDuelOwner Side, const FString& Name);
	FDuelCard* FindMonsterInHand(EDuelOwner Side, const FString& Name);
	FDuelCard* FindCardInDeck(EDuelOwner Side, const FString& Name);
	FDuelCard* FindMonsterInDeck(EDuelOwner Side, TFunctionRef<bool(const FDuelCard&)> Predicate);
	int32 FindMonsterZone(EDuelOwner Side, int32 Uid) const;
	int32 FindSpellZone(EDuelOwner Side, int32 Uid) const;
	FString CardName(const FDuelCard& Card) const;
	/** A face-down card of the opponent: the player may see that it is there, not what it is. */
	static bool IsSecretCard(const FDuelCard& Card);
	/** True for a card that just left the opponent's hand without being shown. */
	bool IsFromHiddenHand(const FDuelCard& Card) const;
	/** The card's name, or "a Set monster" / "a Set card" while it is secret. */
	FString PublicCardName(const FDuelCard& Card) const;
	bool IsName(const FDuelCard& Card, const TCHAR* Name) const;
	bool IsHarpieLady(const FDuelCard& Card) const;
	bool IsElementalHero(const FDuelCard& Card) const;
	bool IsDragon(const FDuelCard& Card) const;
	bool IsWarrior(const FDuelCard& Card) const;
	bool CanBeSpecialSummonedByEffect(const FDuelCard& Card) const;

	// ---- stats and continuous effects ----
	int32 EquipAtkBonus(const FDuelCard& Card) const;
	int32 EquipDefBonus(const FDuelCard& Card) const;
	/** Shared legacy Field Spell stat ladder used by GetAtk (bAtkStyle) and GetDef. */
	void ApplyFieldStats(int32& Value, const FDuelCard& Card, bool bAtkStyle) const;
	bool HasField(EDuelOwner Side, const TCHAR* Name) const;
	bool IsPersistentSpellTrap(const FDuelCard& Card) const;
	bool IsFieldSpellCard(const FDuelCard& Card) const;
	bool IsManualTrapCard(const FDuelCard& Card) const;
	bool IsContinuousTrap(const FString& Name) const;

	// ---- summoning ----
	bool CanSpecialSummon(const FDuelCard& Card);
	FString SpecialSummonLabel(const FDuelCard& Card) const;
	/** Places the hand monster once its Special Summon cost is paid. */
	void CompleteSpecialSummon(EDuelOwner Side, int32 Uid);
	void OnSummon(FDuelCard& Card, bool bSpecial, int32 TributeCount = 0, bool bFlipSummon = false);
	void TriggerEndPhaseEffects(EDuelOwner Side);
	void AiAnswerSummon(FDuelCard& Summoned, bool bNormalSummon);
	void TriggerSummonTraps(FDuelCard& Summoned, bool bNormalSummon);
	void SpecialSummonAttributeFromDeck(const FDuelCard& Source, const FString& Attribute, int32 MaxAtk);
	/** Special Summons a card from the hand or the Deck in Attack Position; a searched Deck is shuffled. */
	/** bAnyPosition: the card text leaves the battle position to the summoning duelist. */
	bool SummonFromHandOrDeck(EDuelOwner Side, int32 Uid, const TCHAR* InLogType, bool bAnyPosition = true);
	/** Hero Signal answers a monster of this side that fell in battle. */
	void OfferHeroSignal(EDuelOwner Side);
	void ActivateHeroSignal(EDuelOwner Side, int32 SignalUid, int32 HeroUid);
	TArray<int32> ElementalHeroUids(EDuelOwner Side) const;
	/** Card names a duelist picks from in the Deck, in an order that does not give away the Deck. */
	void SortByName(TArray<int32>& Uids) const;
	/** What the engine-coded monsters do to the loser of a battle, whoever attacked. */
	void AfterBattleKill(int32 KillerUid, const FDuelCard& Fallen);
	/** Aqua Spirit and Garuda the Wind Spirit turn one face-up monster of Victim. */
	void OfferPositionChange(const FDuelCard& Source, EDuelOwner Victim);
	void AddFromDeckToHand(EDuelOwner Side, const FString& Name, int32 Limit = 1);
	void SpecialSummonHarpieSisters(EDuelOwner Side, const FDuelCard& Source);

	// ---- battle ----
	bool CanAttack(const FDuelCard& Card) const;
	/** Turns the target over and lets Damage Step effects answer; false when the battle is already settled. */
	bool OpenDamageStep(FDuelCard& Attacker, FDuelCard* Target);
	void ResolveBattle(int32 AttackerUid, int32 TargetUid, bool bWasFaceDown);
	void ApplyBattleDamage(EDuelOwner Receiver, int32 Amount, int32 SourceUid, int32 ReceiverCardUid);
	void AfterAttack(FDuelCard& Attacker);
	/** The effects a monster has when it is destroyed and sent to the Graveyard. */
	void DrawForPoisonDrawFrog(const FDuelCard& Frog);
	void ResolveFallenMonster(const FDuelCard& Dead, bool bWasFaceUp);
	FDuelCard* PickAttackTrap(EDuelOwner Defender, FDuelCard& Attacker, FDuelCard* Target);
	bool ResolveAttackTrap(FDuelCard& Trap, EDuelOwner Defender, FDuelCard& Attacker, FDuelCard*& Target, EDuelOwner AttackerSide,
		bool bRevealed = false);
	void TriggerFlipEffect(FDuelCard& Card, EDuelOwner Side);
	/** Returns true when the card was actually moved to the Graveyard/Banished pile. */
	bool DestroyMonster(FDuelCard& Card, bool bByBattle, FDuelCard* Attacker, bool bWasFaceDown, const FString& Reason);
	void SendResolvedTrap(int32 Uid);
	void DestroySpellTrap(FDuelCard& Card, bool bByEffect);
	void DestroyAllMonsters(const FString& Reason);
	void DestroyAllSpellTraps(bool bByEffect);
	void ReturnSpellTrapToHand(FDuelCard& Spell);
	void ReturnAllSpellTrapsToHand(int32 KeepUid);
	void AttachEquip(FDuelCard& Equip, FDuelCard& Target);
	void CleanupEquips(FDuelCard& Card);
	void ReturnControl(FDuelCard& Card);
	/** Moves a monster to Side's field; false when it cannot change control. */
	bool TakeControl(int32 Uid, EDuelOwner Side);
	/** The battle position that suits a monster arriving on Side's field. */
	EDuelPosition PreferredSummonPosition(const FDuelCard& Card, EDuelOwner Side) const;
	/** Asks Chooser to pick one of several named options (the AI takes Default). */
	void RequestOption(EDuelOwner Chooser, const FDuelCard& Source, const FString& Prompt, const TArray<FString>& Labels,
		int32 Default, TFunction<void(int32)> OnPicked);
	void SkipBattlePhases(EDuelOwner Side, int32 Count);
	/** Turn-end bookkeeping that counts whole turns. */
	void CloseTurn(EDuelOwner Side);
	bool bBattlePhaseThisTurn = false;
	/** The monsters fighting right now, and the one that was turned face-up by it. */
	int32 BattleAttackerUid = 0;
	int32 BattleTargetUid = 0;
	int32 BattleFlippedUid = 0;
	/** A Set Trap whose activation was already announced, although it is turned over only when it resolves. */
	int32 AnnouncedTrapUid = 0;
	/** What dealt the most recent damage. */
	FString LastDamageReason;
	/** Applies damage and returns the Life Points actually lost (0 when clamped). */
	int32 InflictDamage(EDuelOwner Side, int32 Amount, const FString& Reason, bool bCheckWinner = true);
	/** Both duelists lose Life Points at the same moment, so it can end in a draw. */
	void InflictDamageToBoth(int32 Amount, const FString& Reason);
	/** What a card's text says about the ways it may be summoned. */
	struct FSummonRules
	{
		bool bNoNormalSummon = false;
		bool bNoSpecialSummon = false;
		bool bNeedsToonWorld = false;
		bool bNotFromGraveyard = false;
	};
	const FSummonRules& GetSummonRules(const FDuelCard& Card) const;
	mutable TMap<int32, FSummonRules> SummonRulesCache;
	bool bDrawPhaseDraw = false;
	bool HasFaceUpCard(EDuelOwner Side, const TCHAR* Name) const;
	bool HasExodia(EDuelOwner Side) const;
	void NotifyDamageTaken(EDuelOwner Side, int32 Amount, bool bByBattle);
	void EndBattlePhaseByEffect();
	void SummonTokens(EDuelOwner Side, const FDuelTokenSpec& Spec, int32 Count);
	/** Marauding Captain and friends: false when the monster may not be chosen. */
	/** Whether the card named as the reason of a destruction is a Spell or Trap, not a monster or a rule. */
	bool IsSpellTrapReason(const FString& Reason) const;
	bool CanBeAttackTarget(const FDuelCard& Attacker, const FDuelCard& Target) const;
	void InflictBattleDamage(EDuelOwner Side, int32 Amount, const FString& Reason);
	void GainLp(EDuelOwner Side, int32 Amount, const FString& Reason);
	void PayLp(EDuelOwner Side, int32 Amount, const FString& Reason);

	// ---- spells, traps, effects ----
	bool CanActivateSpellCard(const FDuelCard& Card);
	bool IsLegalEquipTarget(const FDuelCard& Card, EDuelOwner Side, const FString& Name) const;
	void QueueEquipTargetChoice(FDuelCard& Equip, EDuelOwner Side, const FString& Name);
	void ResolveSpell(FDuelCard& Card);
	void ResolveReviveSpell(FDuelCard& Spell, EDuelOwner Side, EDuelOwner GraveOwner, int32 LpCost, const TCHAR* Reason);
	bool IsLegacyAttackTrapName(const FString& Name) const;
	bool ActivateTrapInternal(FDuelCard& Trap, EDuelOwner Side, bool bAutomatic);
	void ResolveTrap(FDuelCard& Trap);
	/** Activated is the card being answered; the AI weighs its worth (null = always counter). */
	bool TryCounterSpell(EDuelOwner Caster, EDuelOwner Defender, const FDuelCard* Activated = nullptr);
	bool TryCounterTrap(EDuelOwner Caster, EDuelOwner Defender, const FDuelCard* Activated = nullptr);
	bool PerformFusion(const FString& FusionType);
	bool FindFusionOption(EDuelOwner Side, const FString& FusionType, int32* OutResult, TArray<int32>* OutMaterialUids) const;
	TArray<int32> ThunderGiantTargets(const FDuelCard& Giant) const;
	struct FFusionOption
	{
		int32 RecipeIndex = 0;
		int32 ResultUid = 0;
		int32 ResultId = 0;
		/** The cheapest legal materials. */
		TArray<int32> Materials;
		int32 Score = 0;
	};
	struct FRitualOption
	{
		int32 MonsterUid = 0;
		int32 Levels = 0;
		/** Contract with the Abyss: the Levels have to match exactly. */
		bool bExact = false;
		int32 Score = 0;
	};
	static bool IsFusionSpellName(const FString& Name);
	bool IsRitualSpell(const FDuelCard& Card) const;
	/** What it hurts Side to give this card up. */
	int32 MaterialCost(const FDuelCard& Card, EDuelOwner Side) const;
	/** Best option first. */
	TArray<FFusionOption> CollectFusionOptions(EDuelOwner Side, const FString& FusionType) const;
	bool FindFusionMaterials(EDuelOwner Side, const FString& FusionType, int32 RecipeIndex, TArray<int32>& OutUids) const;
	void CollectSlotCandidates(EDuelOwner Side, const FString& FusionType, int32 RecipeIndex, int32 SlotIndex,
		const TArray<int32>& Picked, TArray<int32>& OutUids, int32& OutCount) const;
	bool PerformFusionFor(EDuelOwner Side, const FDuelCard& Source, const FString& FusionType);
	void ChooseFusionMaterials(EDuelOwner Side, const FDuelCard& Source, const FString& FusionType,
		const FFusionOption& Option, const TArray<int32>& Picked);
	void CompleteFusion(EDuelOwner Side, const FString& FusionType, int32 ResultUid, const TArray<int32>& MaterialUids);
	void PlaceFromSpecialProcedure(EDuelOwner Side, const FDuelCard& Card, bool bRitual);
	/** Summon triggers and responses, once the battle position is settled. */
	/** Asks for the battle position of a monster that was just placed; OnChosen finishes its Special Summon. */
	void ChooseSummonPosition(EDuelOwner Side, int32 Uid, TFunction<void(FDuelCard&)> OnChosen);
	/** Cyber Jar: face-up Attack or face-down Defense Position. */
	void ChooseCyberJarPosition(EDuelOwner Side, int32 Uid);
	void FinishSpecialProcedure(EDuelOwner Side, int32 Uid, bool bRitual);
	bool CanUseFusionGate(const FDuelCard& Card, EDuelOwner Side) const;
	bool UseFusionGateFor(EDuelOwner Side, int32 Uid, FString& OutError);
	bool CanContactFuseWith(const FDuelCard& Card, EDuelOwner Side) const;
	/** Best option first; only monsters whose Tributes are available. */
	TArray<FRitualOption> CollectRitualOptions(EDuelOwner Side, const FDuelCard& Spell) const;
	/** The cheapest Tributes that complete Picked; empty when Picked is already enough. */
	bool PlanRitualTributes(EDuelOwner Side, const FRitualOption& Option, const TArray<int32>& Picked, TArray<int32>& OutUids) const;
	bool PerformRitualFor(EDuelOwner Side, const FDuelCard& Spell);
	void ChooseRitualTributes(EDuelOwner Side, const FDuelCard& Spell, const FRitualOption& Option, const TArray<int32>& Picked);
	void CompleteRitual(EDuelOwner Side, int32 MonsterUid, const TArray<int32>& TributeUids);
	bool HasEquipTarget(EDuelOwner Side, const FString& Name) const;
	FDuelCard* ChooseEquipTarget(EDuelOwner Side, const FString& Name);
	TArray<FDuelActionInfo> GetMonsterEffectActionsFor(const FDuelCard& Card);
	bool CanActivateMonsterEffect(const FDuelCard& Card);
	bool IsNormalSummonLocked(const FDuelCard& Card) const;

	// ---- AI (DADuelEngineAI.cpp) ----
	/** One kind of thing the AI can do in a Main Phase. */
	enum class EAiActionKind : uint8
	{
		None,
		Spell,
		NormalSummon,
		SpecialSummon,
		FlipSummon,
		MonsterEffect,
		SetCard,
		SetTrap,
		ChangePosition,
		FieldFusion,
		ContactFusion
	};
	struct FAiAction
	{
		EAiActionKind Kind = EAiActionKind::None;
		int32 Uid = 0;
		int32 Score = 0;
		TArray<int32> TributeUids;
		bool bSet = false;
	};
	/** Plays the active side's Main Phase to the end (or until a player question suspends it). */
	void AiPlayMainPhase();
	/** Performs the single best remaining Main Phase action; false when nothing is worth doing. */
	bool AiTakeMainAction();
	void AiCollectSpellActions(TArray<FAiAction>& Out);
	void AiCollectSummonActions(TArray<FAiAction>& Out);
	void AiCollectFieldActions(TArray<FAiAction>& Out);
	bool AiPerform(const FAiAction& Action);
	void AiPerformNormalSummon(const FAiAction& Action);
	bool AiSetSpellTrap(int32 Uid);
	void AiActivateSpellCard(FDuelCard& Card);
	void AiPlayBattlePhase();
	/** True when at least one attack this Battle Phase is worth declaring. */
	bool AiWantsBattlePhase() const;
	struct FAiAttackPlan
	{
		int32 AttackerUid = 0;
		int32 TargetUid = 0;
		int32 Score = 0;
		/** Battle damage the whole plan deals when nothing interferes. */
		int32 Damage = 0;
	};
	/** The first attack of the best way to spend every attack that is left. */
	FAiAttackPlan AiPlanAttacks(const TSet<int32>& Refused) const;
	/** Worth of one attack; Target == nullptr is a direct attack.  <= 0 means do not. */
	int32 AiScoreAttack(const FDuelCard& Attacker, const FDuelCard* Target) const;
	/** Lets the AI answer the player's play with a Set card it activates by choice. */
	void AiRespondWithSetCard(EDuelTimingWindow Window);
	/** Whether the AI spends a counter Trap on this activation. */
	bool AiWantsToCounter(EDuelOwner Side, const FDuelCard* Activated) const;
	void AiDiscardToLimit();
	const FDuelAiProfile& AiProfile(EDuelOwner Side) const;
	float AiWeight(EDuelOwner Side, const TCHAR* Key, float Default) const { return AiProfile(Side).Weight(Key, Default); }
	int32 AiTasteBonus(const FDuelCard& Card) const;
	/** Worth of holding a card, on a scale where an average card is 100. */
	int32 AiCardValue(const FDuelCard& Card) const;
	/** Worth of a card on the field to its controller, as Viewer can see it. */
	int32 AiFieldValue(const FDuelCard& Card, EDuelOwner Viewer) const;
	int32 AiBoardValue(EDuelOwner Side, EDuelOwner Viewer, bool bMonsters, bool bSpells) const;
	int32 AiBestAtk(EDuelOwner Side, bool bAttackPositionOnly) const;
	int32 AiLowestHandValue(EDuelOwner Side, int32 ExceptUid) const;
	int32 AiSpellBenefit(const FDuelCard& Card);
	int32 AiFieldSpellBenefit(const FDuelCard& Card);
	/** Worth of the best Fusion Summon of this kind, 0 when there is none. */
	int32 AiFusionBenefit(EDuelOwner Side, const FString& FusionType) const;
	int32 AiMonsterEffectBenefit(const FDuelCard& Card);
	int32 AiSetCardBenefit(const FDuelCard& Card);
	int32 AiRemovalBenefit(EDuelOwner Side, const FDuelCard& Target) const;
	int32 AiSummonValue(const FDuelCard& Card, EDuelOwner Side, bool bSet) const;
	bool AiChooseTributes(EDuelOwner Side, int32 Count, TArray<int32>& OutUids, int32& OutCost, int32& OutBestAtk) const;
	bool AiHasFlipEffect(const FDuelCard& Card) const;
	/** False for a Spell/Trap that has neither an engine handler nor a script. */
	bool HasCardEffect(const FDuelCard& Card) const;
	static bool IsCounterCardName(const FString& Name);
	/** False on the first turn of a normal duel: the opening duelist cannot attack. */

	// ---- side-neutral versions of the player's field actions ----
	bool SpecialSummonFor(EDuelOwner Side, int32 Uid, FString& OutError);
	bool FlipSummonFor(EDuelOwner Side, int32 Uid, FString& OutError);
	bool CanFlipSummon(const FDuelCard& Card) const;
	bool ChangePositionFor(EDuelOwner Side, int32 Uid, FString& OutError);
	bool CanChangePosition(const FDuelCard& Card) const;

	/**
	 * The tail of the player's End-Phase handoff (turn-end log, END PHASE
	 * visual, AI-turn flag).  Used by FinishPlayerTurn, the hand-limit
	 * discard path and the deferred-handoff resume, so all three emit the
	 * same presentation.
	 */
	void FinalizePlayerEndPhaseHandoff();
	/**
	 * Completes a handoff that was deferred behind a pending player prompt.
	 * No-op while the prompt queue still holds a player question.
	 */
	void ContinueDeferredPlayerHandoff();

	void OnSpellActivated(const FDuelCard& Spell);
	FDuelVisualEvent& EmitVisual(EDuelVisualEventType Type, EDuelOwner Side, const FDuelCard* Card = nullptr,
		int32 Amount = 0, const FString& Text = FString(), bool bFaceDown = false,
		const FDuelVisualEventTargetInfo* TargetInfo = nullptr);
	void Log(const FString& Message, const FString& Tone = TEXT("normal"));
	FString Verb(EDuelOwner Side, const TCHAR* ThirdPerson, const TCHAR* SecondPerson) const;

	UCardDatabaseSubsystem* Database = nullptr;
	FRandomStream Random;
	int32 Seed = 0;

	FDuelSide Player;
	FDuelSide Opponent;
	EDuelOwner ActiveSide = EDuelOwner::Player;
	EDuelPhase Phase = EDuelPhase::Main1;
	int32 TurnNumber = 0;
	bool bStarted = false;
	bool bWinnerSet = false;
	/** Authoritative drawn-duel flag.  When true, Winner is not meaningful. */
	bool bDraw = false;
	EDuelOwner Winner = EDuelOwner::Player;
	bool bAwaitingDiscard = false;
	bool bAiTurnPending = false;
	bool bAiRunning = false;
	/**
	 * True when FinishPlayerTurn (or the hand-limit discard path) wants to run
	 * the opponent's turn but a player prompt is still pending; AnswerChoice /
	 * CancelChoice resume the handoff once the queue is clear (D2).
	 */
	bool bPlayerEndHandoffDeferred = false;
	FString LastAiMessage;

	// ---- rules architecture (additive, A04) ----
	TArray<FDuelChoiceRequest> PendingChoices;
	TMap<int32, TFunction<void(const FDuelChoiceRequest&, const TArray<int32>&)>> ChoiceResolvers;
	/** Cards whose post-activation cleanup waits for their pending choice. */
	TSet<int32> PendingActivationCleanupUids;
	int32 NextChoiceRequestId = 1;
	bool bAutoAnswerAiChoices = true;
	bool bAutoAnswerAllChoices = false;

	TArray<FDuelChainLink> ChainLinks;
	TArray<FDuelChainLink> LastResolvedChain;
	TArray<int32> ResolvedChainOrder;
	TFunction<void(const FDuelChainLink&)> ChainEffectResolver;
	bool bEnforceChainSpellSpeeds = true;

	TMap<int32, FDuelActivationRule> ActivationRules;
	bool bEnforceActivationTiming = false;
	bool bLegacyAutomaticTraps = true;

	/** Player response windows (see SetPlayerResponseWindows). */
	bool bPlayerResponseWindows = true;
	/** Turn number on which the player chose "pass for the rest of this turn". */
	int32 PlayerPassTurn = -1;
	/** Work that waits for the player's current questions (and their follow-ups). */
	TArray<TFunction<void()>> DeferredContinuations;
	bool bRunningContinuations = false;

	enum class EAiTurnStage : uint8
	{
		Idle,
		Begin,
		Main,
		BattleStart,
		Battle,
		BattleEnd,
		Main2,
		EndPhase,
		EndWindow,
		Handoff
	};
	/** Where a suspended opponent turn resumes. */
	EAiTurnStage AiTurnStage = EAiTurnStage::Idle;
	int32 AiStepRepeats = 0;
	/** How often each (card, action) was tried this turn, so no idea is retried forever. */
	TMap<int32, int32> AiAttempts;
	EDuelFirstTurn FirstTurn = EDuelFirstTurn::Player;
	EDuelOwner FirstSide = EDuelOwner::Player;
	FDuelAiProfile PlayerAiProfile;
	FDuelAiProfile OpponentAiProfile;

	FDuelBannedListRuleset BannedList;

	bool bScenarioActive = false;
	FDuelScenario ActiveScenario;
	int32 ScenarioPlayerTurns = 0;
	int32 DuelTurnLimit = 0;
	float DuelTimeLimitSeconds = 0.f;
	float ScenarioElapsedSeconds = 0.f;
	bool bScenarioObjectiveComplete = false;

	FDuelAnteState AnteState;
	TFunction<void(const FDuelAnteState&)> AnteResultHook;

	FDuelResultStats ResultStats;
	bool bApplyingBattleDamage = false;

	/** House hand limit shared with the diagnostics/self-test translation unit. */
	static constexpr int32 HandLimit = 6;

	/** Data-script runtime; owns the loaded Content/Data/Effects scripts. */
	TUniquePtr<FDAEffectRuntime> EffectRuntime;

	FString PlayerDeckId = TEXT("fire");
	FString OpponentDeckId = TEXT("jaden");
	FString OpponentDisplayName = TEXT("Jaden Yuki");
	FString OpponentCharacterId = TEXT("jaden");
	int32 UidCounter = 0;

	TArray<FDuelLogEntry> LogEntries;
	TArray<FDuelVisualEvent> VisualEvents;
};
