// Duel Academy Island - data-driven card effect runtime (A04).
//
// Consumes the A05 JSON scripts in Content/Data/Effects/scripts.  The legacy
// 137-card handlers remain the fallback; a data script is additive and only
// runs when the runtime is asked to fire the matching trigger.

#pragma once

#include "CoreMinimal.h"
#include "DADuelEngine.h"
#include "Dom/JsonObject.h"

class FJsonObject;

enum class EDEffectTrigger : uint8
{
	None,
	OnDuelStart,
	OnTurnStart,
	OnTurnEnd,
	OnActivate,
	OnNormalSummon,
	OnSpecialSummon,
	OnFlipSummon,
	OnSummon,
	OnFlip,
	OnBattleStart,
	OnAttackDeclared,
	OnAttackTarget,
	OnDamageStep,
	OnDamageCalculated,
	OnDamageStepEnd,
	OnBattleDamage,
	OnBattleDestroy,
	OnBattleDestroyByAttacker,
	OnDestroy,
	OnSentToGraveyard,
	OnRemovedFromField,
	OnPositionChange,
	OnDraw,
	OnLpGain,
	OnDamageTaken,
	OnSpellActivated,
	OnTrapActivated,
	OnBanished,
	OnEquip,
	OnStandby,
	/** A monster was Set from the hand; the event card is that monster. */
	OnSet,
	OnMain,
	OnEnd,
	OnChain,
	OnRitualSummon,
	OnFusionSummon,
	OnTributeSummon,
	InherentSummon,
	Continuous,
	EquipContinuous,
	FieldContinuous,
	Manual
};

/** What a Spell/Trap mainly does; the AI orders its plays by it. */
enum class EDEffectRole : uint8
{
	Other,
	Draw,
	Backrow,
	Search,
	Removal,
	Summon,
	Burn
};

struct FDEffectEvent
{
	EDEffectTrigger Trigger = EDEffectTrigger::None;
	FDuelCard SourceCard;
	FDuelCard EventCard;
	EDuelOwner SourceController = EDuelOwner::Player;
	EDuelOwner EventController = EDuelOwner::Player;
	FString SummonType;
	FString Reason;
	int32 AttackerUid = 0;
	int32 AttackTargetUid = 0;
	int32 DamagedUid = 0;
	int32 DamageAmount = 0;
	EDuelOwner DamageReceiver = EDuelOwner::Player;
	int32 TributeCount = 0;
	/** The card was discarded as a cost or to the hand limit. */
	bool bCostDiscard = false;
	EDuelPosition PreviousPosition = EDuelPosition::Attack;
	int32 ChainLink = 0;
	bool bFromField = false;
	bool bByBattle = false;
	bool bDirectAttack = false;
	bool bDamageStep = false;
	/** First card of a draw: "each time you draw a card (or cards)". */
	bool bFirstOfBatch = true;
	/** The card was drawn in the Draw Phase. */
	bool bDrawPhase = false;
	FString SourceZoneAtEvent;
	FString CustomContext;
};

struct FDEffectScript
{
	int32 CardId = 0;
	FString Id;
	EDEffectTrigger Trigger = EDEffectTrigger::None;
	TSharedPtr<FJsonObject> Condition;
	TSharedPtr<FJsonObject> Target;
	TArray<TSharedPtr<FJsonObject>> Costs;
	TArray<TSharedPtr<FJsonObject>> Operations;
	FString Duration;
	bool bOptional = false;
	int32 SpellSpeed = 1;
	bool bOncePerTurn = false;
	bool bOncePerDuel = false;
	FString SourceText;

	bool IsValid() const { return CardId > 0 && !Id.IsEmpty() && Operations.Num() > 0; }
};

/** Card id -> its scripts. */
using FDEffectScriptMap = TMap<int32, TArray<FDEffectScript>>;

/**
 * Runtime state and script execution.  The engine owns one instance; A09/A10
 * can inspect it through FDuelEngine::GetEffectRuntime().
 */
class DUELACADEMYISLAND_API FDAEffectRuntime
{
public:
	explicit FDAEffectRuntime(FDuelEngine* InEngine);
	~FDAEffectRuntime();

	bool LoadDefaultScripts(FString& OutError);
	bool LoadScriptsFromDirectory(const FString& Directory, FString& OutError);
	bool LoadScriptJsonText(const FString& JsonText, FString& OutError);
	void ResetForNewDuel();

	int32 GetLoadedCardCount() const { return ScriptsByCard->Num(); }
	int32 GetLoadedScriptCount() const;
	bool HasScript(int32 CardId) const { return ScriptsByCard->Contains(CardId); }
	int32 GetScriptCount(int32 CardId) const;
	FString GetScriptId(int32 CardId, int32 ScriptIndex) const;
	EDEffectTrigger GetScriptTrigger(int32 CardId, int32 ScriptIndex) const;

	// Event bus (called by the engine and by the self-test).
	void OnDuelStart();
	void OnTurnStart(EDuelOwner Side);
	void OnDraw(EDuelOwner Side, const FDuelCard& Card, bool bFirstOfBatch = true);
	void OnLpGained(EDuelOwner Side, int32 Amount);
	/** Side activated a Spell or Trap Card, whether or not it resolves. */
	void OnCardActivated(EDuelOwner Side, bool bTrap, const FDuelCard* Card);
	void OnDamageTaken(EDuelOwner Side, int32 Amount, bool bByBattle);
	void OnStandby(EDuelOwner Side);
	void OnMonsterSet(const FDuelCard& Card, int32 TributeCount);
	void OnMain(EDuelOwner Side);
	void OnBattleStart(EDuelOwner Side);
	void OnBattleEnd();
	void OnEnd(EDuelOwner Side);
	void OnSummon(FDuelCard& Card, bool bSpecial, bool bFlipSummon, int32 TributeCount);
	void OnFlip(FDuelCard& Card);
	void OnFusionSummon(FDuelCard& Card);
	void OnRitualSummon(FDuelCard& Card);
	void OnActivate(FDuelCard& Card);
	/**
	 * Pays what activating Card costs, before its effect resolves: for a negated activation, or (bKeep) for one the
	 * other duelist may still answer.  A kept payment is used when the card resolves, so nothing is paid twice.
	 */
	void PayActivationCosts(const FDuelCard& Card, bool bKeep);
	void OnChain(const FDuelChainLink& Link);
	void OnAttackDeclared(FDuelCard& Attacker, FDuelCard* Target);
	void OnAttackTarget(FDuelCard& Attacker, FDuelCard* Target);
	void OnDamageStep(FDuelCard& Attacker, FDuelCard* Target);
	void OnDamageCalculated(FDuelCard& Attacker, FDuelCard* Target);
	/**
	 * End of the Damage Step.  Both battling monsters are passed as they were
	 * before damage calculation, because either may be gone by now.  Effects
	 * that last "during the Damage Step only" end here.
	 */
	void OnDamageStepEnd(const FDuelCard& Attacker, const FDuelCard* Target);
	void OnBattleDamage(EDuelOwner Receiver, int32 Amount, FDuelCard& Attacker, FDuelCard* Target, bool bDirect);
	void OnBattleDestroyByAttacker(FDuelCard& Attacker, const FDuelCard& Destroyed);
	void OnPositionChanged(FDuelCard& Card, EDuelPosition PreviousPosition);
	void OnCounterTrapResponse(FDuelCard& Trap, int32 TargetChainLink);
	/**
	 * Destruction notification.  bToGraveyard is supplied explicitly by the
	 * engine (false when a replacement effect banishes/returns the card) so
	 * on_destroy still fires for every destruction while on_sent_to_graveyard
	 * only fires when the card actually reached the Graveyard.
	 */
	void OnDestroyed(const FDuelCard& Card, bool bByBattle, const FString& Reason, bool bToGraveyard = true);
	void OnSentToGraveyard(const FDuelCard& Card, bool bFromField, const FString& Reason);
	void OnCardLeftField(const FDuelCard& Card);
	void OnBanished(const FDuelCard& Card);
	void OnEquipped(const FDuelCard& Equip, const FDuelCard& Bearer);
	void RecomputeContinuous();

	/**
	 * Generic fire entry for custom triggers and the self-test.
	 *
	 * Events raised while another event/effect is executing are queued and
	 * dispatched FIFO once the current effect finishes, so effect-driven
	 * summons/destruction/leave-field events are not dropped.  The return value
	 * is the number of scripts started for this event and its queued cascade;
	 * a nested call returns 0 because its event is only queued.
	 */
	int32 FireEvent(const FDEffectEvent& Event);

	/** Execute a manual / ignition script by its position in the card's script list. */
	bool ActivateManualScript(int32 CardUid, int32 ScriptIndex, FString& OutError);
	bool ActivateInherentSummon(int32 CardUid, FString& OutError);
	bool HasInherentSummon(const FDuelCard& Card) const;
	bool HasManualEffect(const FDuelCard& Card) const;
	/** Script indices of the card's manual effects that could start right now. */
	TArray<int32> GetAvailableManualScripts(const FDuelCard& Card) const;
	FString GetScriptLabel(int32 CardId, int32 ScriptIndex) const;
	int32 EstimateManualScript(const FDuelCard& Card, int32 ScriptIndex) const;
	TArray<FDuelActionInfo> GetManualActions(const FDuelCard& Card) const;

	// Queries used by the engine.
	int32 GetAtkModifier(int32 Uid) const;
	int32 GetDefModifier(int32 Uid) const;
	int32 GetSpellSpeedOverride(int32 CardId) const;
	/** Traps are locked for everyone (Jinzo), or for this side only when Side is given. */
	bool IsTrapActivationLocked() const { return bTrapActivationLocked; }
	bool IsTrapActivationLocked(EDuelOwner Side) const { return bTrapActivationLocked || TrapLockSides.Contains(static_cast<uint8>(Side)); }
	bool IsCardActivationLocked(const FDuelCard& Card) const;
	bool IsTrapEffectNegated() const { return bTrapEffectNegated; }
	bool IsSpellActivationLocked() const { return bSpellActivationLocked; }
	/** Imperial Order: face-up Spells do nothing. */
	bool IsSpellEffectNegated() const { return bSpellEffectsNegated; }
	bool IsFlipEffectNegated() const { return bFlipEffectsNegated; }
	bool IsBattlePhaseLocked() const { return bBattlePhaseLocked; }
	bool IsGraveyardSealed() const { return bGraveyardSealed; }
	int32 GetLevelModifier(int32 Uid) const { const int32* Value = ContinuousLevelModifiers.Find(Uid); return Value ? *Value : 0; }
	bool IsMonsterEffectLocked() const { return bMonsterEffectLocked; }
	bool IsFusionAllowed(const FString& FusionType) const { return AllowedFusionTypes.Contains(FusionType); }
	bool ShouldRedirectBattleDamage(int32 CardUid, EDuelOwner DamageReceiver, EDuelOwner& OutReceiver) const;
	bool ShouldPreventBattleDamage(EDuelOwner Side) const { return PreventBattleDamageSides.Contains(static_cast<uint8>(Side)); }
	bool IsBattleDamageZeroFor(int32 CardUid) const { return BattleDamageZeroUids.Contains(CardUid); }
	float GetBattleDamageMultiplier(int32 CardUid) const;
	bool HasPiercing(int32 CardUid) const { return PiercingUids.Contains(CardUid) || ContinuousPiercingUids.Contains(CardUid); }
	bool HasExtraAttack(int32 CardUid) const { return ExtraAttackUids.Contains(CardUid) || ContinuousExtraAttackUids.Contains(CardUid); }

	/** Battle permission checks.  These fold continuous and turn-scoped locks. */
	bool CanCardAttack(const FDuelCard& Attacker) const;
	bool CanDeclareAttack(const FDuelCard& Attacker, bool bDirect) const;
	bool CanAttackDirectly(const FDuelCard& Attacker) const;
	bool MustAttack(const FDuelCard& Attacker) const;
	/** False while a card effect makes this attacker choose another monster (Toon Monsters). */
	bool CanTarget(const FDuelCard& Attacker, const FDuelCard& Target) const;
	bool SharesBattleDamage(int32 Uid) const { return ShareDamageUids.Contains(Uid); }
	/** Whether this side may not remove cards in a Graveyard from play (Kycoo the Ghost Destroyer). */
	bool IsGraveBanishLocked(EDuelOwner Side) const { return GraveBanishLockSides.Contains(static_cast<uint8>(Side)); }
	bool IsPositionChangeLocked(const FDuelCard& Card) const;
	int32 GetMaxAttackers(EDuelOwner Side) const;
	bool ConsumeAttackNegated();
	/** Ancient Gears: no Spell or Trap may answer this monster's attack. */
	bool AreAttackResponsesLocked(int32 AttackerUid) const { return AttackResponseLockUids.Contains(AttackerUid); }
	/** Eagle Eye: no Trap may answer this monster's Normal Summon. */
	bool AreSummonResponsesLocked(int32 Uid) const { return SummonResponseLockUids.Contains(Uid); }
	/** Marauding Captain: false while another effect shields this monster. */
	bool CanBeAttacked(const FDuelCard& Target) const { return !ShieldedFromAttackUids.Contains(Target.Uid); }
	/** What the monster's controller has to give up for each attack it declares. */
	int32 GetAttackLpCost(int32 Uid) const { const int32* Lp = AttackLpCosts.Find(Uid); return Lp ? *Lp : 0; }
	int32 GetAttackTributeCost(int32 Uid) const { const int32* Count = AttackTributeCosts.Find(Uid); return Count ? *Count : 0; }
	bool ShouldPreventEffectDamage(EDuelOwner Side) const { return PreventEffectDamageSides.Contains(static_cast<uint8>(Side)); }
	bool IsControlLocked(int32 Uid) const { return ControlLockUids.Contains(Uid); }
	/** The monsters this one destroys by battle have their effects negated. */
	bool NegatesBattleVictims(int32 Uid) const { return NegateVictimUids.Contains(Uid); }
	bool NegatesFlipVictims(int32 Uid) const { return NegateVictimUids.Contains(Uid) || NegateFlipVictimUids.Contains(Uid); }
	/** Protector of the Sanctuary: this side draws in its Draw Phase only. */
	bool IsEffectDrawLocked(EDuelOwner Side) const { return DrawLockSides.Contains(static_cast<uint8>(Side)); }
	void NegateEffectsInGraveyard(int32 Uid) { NegatedUids.Add(Uid); }

	/** Destruction replacement / destination hooks. */
	bool ShouldPreventDestruction(const FDuelCard& Card, bool bByBattle, const FString& Reason) const;
	bool ShouldBanishInsteadOfGrave(const FDuelCard& Card) const;
	bool IsBanishedOnLeaving(int32 Uid) const { return BanishInsteadOfGraveUids.Contains(Uid) || ContinuousBanishInsteadOfGraveUids.Contains(Uid); }
	/** Monsters each monster destroyed by battle this turn (Insect Queen). */
	int32 BattleKillsThisTurn(int32 Uid) const { return BattleKills.FindRef(Uid); }
	/** Uses up "once per turn, not destroyed by battle" (Gyroid). */
	void ConsumeBattleProtection(int32 Uid);

	/** Persistence / continuous registration queries used by the engine. */
	bool ShouldStayOnFieldAfterActivation(const FDuelCard& Card) const;
	bool HasEquipStatScript(int32 CardId) const;
	bool HasFieldStatScript(int32 CardId) const;
	/** True when a data-script Equip Spell has a legal face-up target right now. */
	bool HasLegalEquipTarget(const FDuelCard& Card) const;
	/**
	 * True when one of the card's on_activate scripts could start right now:
	 * its condition holds, its target selector has enough candidates and its
	 * costs can be paid.  Cards without on_activate scripts return bNoScript.
	 */
	bool CanActivateScriptNow(const FDuelCard& Card, bool bNoScript = true) const;
	/** True for Traps whose scripts only fire on an event (summon, attack, ...). */
	bool HasEventTrapTrigger(int32 CardId) const;

	/**
	 * Player response windows: while FDuelEngine::UsesPlayerResponseWindows()
	 * is true, an event-triggered Set Trap the player controls is not started
	 * automatically.  Its legal activation is recorded here instead and the
	 * engine offers it in the matching response window.
	 */
	int32 GetDeferredResponseCount() const { return DeferredResponses.Num(); }
	int32 GetDeferredResponseCardUid(int32 Index) const;
	/** Re-checks the recorded source, event card, condition and targets. */
	bool IsDeferredResponseLegal(int32 Index) const;
	/** Starts the recorded script (re-checking its source and condition). */
	bool RunDeferredResponse(int32 Index);
	void ClearDeferredResponses() { DeferredResponses.Reset(); }
	bool HasScriptTrigger(int32 CardId, EDEffectTrigger Trigger) const;

	// AI estimates (DAEffectRuntimeAI.cpp).  An average card is worth 100.
	/** Net worth of activating this card's scripts for Trigger now; 0 when none can start. */
	int32 EstimateActivation(const FDuelCard& Card, EDEffectTrigger Trigger) const;
	/** The card does nothing but change ATK or DEF, so it may be activated in the Damage Step. */
	bool IsBattleTrick(const FDuelCard& Card) const;
	/** The changes such a card would make to one battle.  False when it cannot be activated or changes nothing. */
	bool ProjectBattleTrick(const FDuelCard& Card, int32 AttackerUid, int32 TargetUid, int32& OutAttackerAtk,
		int32& OutTargetAtk, int32& OutTargetDef, int32& OutCost) const;
	/** What the card's own on-summon and continuous scripts add to Normal Summoning it. */
	int32 EstimateSummonEffect(const FDuelCard& Card) const;
	int32 EstimateCosts(const FDuelCard& Card, EDEffectTrigger Trigger) const;
	EDEffectRole GetEffectRole(int32 CardId) const;
	/** True for cards that put themselves back on the Deck when sent to the Graveyard for free. */
	bool ReturnsToDeckTop(int32 CardId) const;
	/** True when the card's own Special Summon procedure could be performed now. */
	bool CanInherentSummon(const FDuelCard& Card) const;

	/** Summon and activation locks. */
	bool IsSummonLocked(EDuelOwner Side, bool bSpecial) const;
	bool IsMonsterSetLocked(EDuelOwner Side) const;
	bool IsFlipSummonLocked(EDuelOwner Side) const;

	// Rules that face-up cards change for everyone (DAEffectRuntimeSpecials.cpp).
	/** Attributes a card has besides the printed one, wherever it is. */
	void GetExtraAttributes(int32 CardId, TArray<FString>& OutAttributes) const;
	bool IsTributeLocked() const { return bTributeLocked; }
	bool IsFaceDownSetLocked() const { return bFaceDownSetLocked; }
	int32 GetHandPlayCost() const { return HandPlayCost; }
	bool IsHandRevealed(EDuelOwner Side) const;
	bool CanUseFreshTraps(EDuelOwner Side) const { return TrapHasteSides.Contains(static_cast<uint8>(Side)); }
	bool CanAttackInDefense(int32 Uid) const { return DefenseAttackUids.Contains(Uid); }
	/** Gravekeeper's Vassal: what this monster deals in battle is effect damage. */
	bool DealsEffectDamage(int32 Uid) const { return EffectDamageUids.Contains(Uid); }
	/** The monster that this one is going to destroy because they fought (Kaminote Blow); called at the end of each battle. */
	void DestroyDoomedBattlers(const FDuelCard& Attacker, const FDuelCard& Target);

	int32 GetLastRandomResult() const { return LastRandomResult; }
	const TArray<int32>& GetLastRandomResults() const { return LastRandomResults; }
	int32 GetCounterCount(int32 Uid, const FString& Counter) const;
	bool AddCounter(int32 Uid, const FString& Counter, int32 Amount, int32 Max);
	bool RemoveCounter(int32 Uid, const FString& Counter, int32 Amount);
	/** Counters on every card this side controls, and paying with them. */
	int32 CountSideCounters(EDuelOwner Side, const FString& Counter) const;
	bool SpendSideCounters(EDuelOwner Side, const FString& Counter, int32 Amount);

	int32 GetPromptCount() const { return PromptCount; }
	int32 GetExecutedScriptCount() const { return ExecutedScripts; }
	/** The effects that ran to their end in this duel. */
	const TSet<FString>& GetExecutedScriptIds() const { return ExecutedScriptIds; }
	int32 GetFailedScriptCount() const { return FailedScripts; }
	void ResetTestStats();

private:
	struct FPendingEffectEvent
	{
		FDEffectEvent Event;
		/** Skip at dispatch time if the card no longer sits in a Graveyard. */
		bool bRequireGraveyardDestination = false;
	};

	struct FDEffectStats
	{
		int32 Atk = 0;
		int32 Def = 0;
	};

	struct FDEffectContext
	{
		FDEffectScript Script;
		FDuelCard SourceCard;
		FDEffectEvent Event;
		EDuelOwner Chooser = EDuelOwner::Player;
		TArray<int32> TargetUids;
		TArray<int32> CostUids;
		/** ATK/DEF the involved monsters had when the effect began to resolve. */
		TMap<int32, FDEffectStats> Stats;
		/** Cards already chosen for a cost or operation with its own selector. */
		struct FStepPick
		{
			TSharedPtr<FJsonObject> Step;
			TArray<int32> Uids;
		};
		TArray<FStepPick> StepPicks;
		/** Where to continue after a player's pick suspended the script. */
		int32 OperationIndex = 0;
		bool bCostsPaid = false;
		/** The activation was negated: the costs are still paid, nothing else happens. */
		bool bCostsOnly = false;
		/** With bCostsOnly: remember the payment for when the card resolves. */
		bool bKeepPayment = false;
		/** The other duelist had their chance to negate this monster effect. */
		bool bNegationOffered = false;
		/** The card "ref" filters and per_level amounts compare with. */
		FDuelCard Reference;
		int32 ReferenceAtk = 0;
	};

	struct FDeferredResponse
	{
		FDEffectScript Script;
		FDuelCard SourceCard;
		FDEffectEvent Event;
	};

	struct FDEffectModifier
	{
		int32 Uid = 0;
		int32 Atk = 0;
		int32 Def = 0;
		int32 ExpiryTurn = -1;
		FString SourceId;
		FString Duration;
	};

	FDuelEngine* Engine = nullptr;
	/** Usually the shipped scripts, which all duels share; loading others into this duel replaces it by a copy. */
	TSharedRef<const FDEffectScriptMap> ScriptsByCard;
	TMap<int32, TMap<FString, int32>> Counters;
	/** What a card held when it left the field. */
	TMap<int32, TMap<FString, int32>> DepartedCounters;
	TArray<FDEffectModifier> LingeringModifiers;
	TMap<int32, int32> ContinuousAtkModifiers;
	TMap<int32, int32> ContinuousDefModifiers;
	TSet<FString> UsedThisTurn;
	/** Costs already paid for activations that are still waiting for an answer, by card. */
	TMap<int32, FDEffectContext> PaidActivations;
	TSet<FString> UsedThisDuel;
	TSet<FString> AllowedFusionTypes;
	TSet<int32> RedirectBattleDamageUids;
	TSet<uint8> PreventBattleDamageSides;
	TSet<int32> BattleDamageZeroUids;
	TMap<int32, float> BattleDamageMultipliers;
	TMap<int32, float> ContinuousBattleDamageMultipliers;
	TSet<int32> CannotAttackUids;
	TSet<int32> CannotAttackUidsThisTurn;
	TSet<int32> MustAttackUids;
	TSet<int32> DirectAttackAllowedUids;
	TSet<int32> DirectAttackForbiddenUids;
	TSet<int32> PiercingUids;
	TSet<int32> ExtraAttackUids;
	TSet<int32> CannotChangePositionUids;
	TSet<int32> EndBattleDefenseUids;
	TSet<int32> PreventDestructionUids;
	TSet<int32> PreventBattleDestructionUids;
	/** Protected until the current Damage Step ends. */
	TSet<int32> DamageStepProtectedUids;
	/** Continuous: survives one battle each turn; Used holds this turn's. */
	TSet<int32> BattleOncePerTurnUids;
	TSet<int32> UsedBattleProtectionUids;
	TSet<int32> AttackResponseLockUids;
	TSet<int32> SummonResponseLockUids;
	TSet<int32> ShieldedFromAttackUids;
	TSet<int32> ControlLockUids;
	TSet<int32> NegateVictimUids;
	TSet<int32> NegateFlipVictimUids;
	/** Continuous: cards that destroy themselves as things stand now. */
	TSet<int32> SelfDestructUids;
	/** Monsters that cannot attack up to and including this turn. */
	TMap<int32, int32> AttackLockUntilTurn;
	TMap<int32, int32> BattleKills;
	/** Monsters whose player cannot change their position up to and including this turn (Goblin Attack Force). */
	TMap<int32, int32> PositionLockUntilTurn;
	/** Continuous: while one of these monsters is there, the attacker has to choose among them (Toon Monsters). */
	TMap<int32, TArray<int32>> RequiredTargets;
	/** Continuous: battle damage taken through these monsters also hits the other side (Relinquished). */
	TSet<int32> ShareDamageUids;
	/** Continuous: Spell and Trap effects cannot destroy these monsters (Exodia Necross). */
	TSet<int32> SpellTrapProofUids;
	/** Continuous: sides that cannot remove cards in a Graveyard from play (Kycoo). */
	TSet<uint8> GraveBanishLockSides;
	TSet<uint8> DrawLockSides;
	/** Cards whose own effects stay negated until they are summoned again. */
	TSet<int32> NegatedUids;
	TSet<int32> EndPhaseDestroyUids;
	TMap<int32, int32> AttackLpCosts;
	TMap<int32, int32> AttackTributeCosts;
	TSet<uint8> PreventEffectDamageSides;
	TSet<uint8> TrapLockSides;
	TSet<uint8> SpellLockSides;
	TSet<uint8> QuickPlayLockSides;
	TSet<int32> BanishInsteadOfGraveUids;
	TSet<int32> SpiritReturnUids;
	TSet<int32> ContinuousCannotAttackUids;
	TSet<int32> ContinuousMustAttackUids;
	TSet<int32> ContinuousDirectAttackAllowedUids;
	TSet<int32> ContinuousDirectAttackForbiddenUids;
	TSet<int32> ContinuousPiercingUids;
	TSet<int32> ContinuousExtraAttackUids;
	TSet<int32> ContinuousCannotChangePositionUids;
	TSet<int32> ContinuousPreventDestructionUids;
	TSet<int32> ContinuousPreventBattleDestructionUids;
	TSet<int32> ContinuousBanishInsteadOfGraveUids;
	TSet<int32> ContinuousSpiritReturnUids;
	TSet<uint8> CannotAttackSidesThisTurn;
	TSet<uint8> CannotAttackDirectlySidesThisTurn;
	TMap<uint8, int32> MaxAttackersPerSide;
	TMap<uint8, int32> MaxAttackersThisTurn;
	/** What each side may not do: Setting a monster is not a Summon, and a Flip Summon is its own kind. */
	struct FSummonLocks
	{
		TSet<uint8> Normal;
		TSet<uint8> Set;
		TSet<uint8> Flip;
		TSet<uint8> Special;

		void Add(EDuelOwner Side, const FString& Mode);
		void Reset() { Normal.Reset(); Set.Reset(); Flip.Reset(); Special.Reset(); }
	};
	FSummonLocks SummonLocks;
	FSummonLocks ContinuousSummonLocks;
	int32 LastRandomResult = 0;
	/** Heads of the last coin toss, or the total of the last die roll. */
	int32 LastOutcome = 0;
	/** The card the running script moved last ("$last"). */
	int32 LastMovedUid = 0;
	/** How many cards the running script's last moving operation affected. */
	int32 LastMovedCount = 0;
	/** Copy of the running script's reference card, for "ref" filters. */
	mutable FDuelCard ReferenceCard;
	int32 ReferenceCardAtk = 0;
	/** Monsters handed back to their owner when this turn ends. */
	TSet<int32> ControlReturnUids;
	/** Monsters that leave the field when this turn ends, and where they go. */
	TMap<int32, FString> EndPhaseDepartures;
	/** The Type or Attribute a card's controller declared for it. */
	TMap<int32, FString> DeclaredValues;
	TMap<int32, int32> ContinuousLevelModifiers;
	/** Continuous: cards are banished instead of going to the Graveyard. */
	bool bGraveyardSealed = false;
	/** Continuous: nobody can conduct a Battle Phase. */
	bool bBattlePhaseLocked = false;
	bool bSpellEffectsNegated = false;
	bool bFlipEffectsNegated = false;
	TArray<int32> LastRandomResults;
	bool bTributeLocked = false;
	bool bFaceDownSetLocked = false;
	bool bTurnPlayerHandRevealed = false;
	int32 HandPlayCost = 0;
	TSet<uint8> RevealedHandSides;
	TSet<uint8> TrapHasteSides;
	TSet<int32> DefenseAttackUids;
	TSet<int32> EffectDamageUids;
	TSet<FString> LockedCardNames;
	/** Monsters destroyed in the End Phase of a later turn (Zone Eater). */
	TMap<int32, int32> DelayedDestroys;
	/** Whoever battles these monsters this turn is destroyed (Kaminote Blow). */
	TSet<int32> DoomBattlerUids;
	bool bTrapActivationLocked = false;
	bool bTrapEffectNegated = false;
	bool bSpellActivationLocked = false;
	bool bMonsterEffectLocked = false;
	bool bAttackNegated = false;
	bool bExecuting = false;
	bool bRecomputing = false;
	bool bDispatchingEvents = false;
	bool bEventBudgetWarned = false;
	TArray<FPendingEffectEvent> PendingEvents;
	/** The branch of a coin or die that ContinueScript has to run step by step. */
	TArray<TSharedPtr<FJsonObject>> SplicedOperations;
	TArray<FDeferredResponse> DeferredResponses;
	/** Set while RunDeferredResponse starts a script the player chose. */
	bool bForceDeferredStart = false;
	int32 PromptCount = 0;
	int32 ExecutedScripts = 0;
	int32 FailedScripts = 0;
	TSet<FString> ExecutedScriptIds;

	/** Checks one card's script file and adds it to InOutScripts, which stays as it was when the file is refused. */
	bool ParseScripts(const FString& JsonText, FDEffectScriptMap& InOutScripts, FString& OutError) const;
	FString ScriptKey(int32 SourceUid, const FDEffectScript& Script) const;
	int32 FireEventInternal(const FDEffectEvent& Event, bool bRequireGraveyardDestination);
	int32 DispatchEvent(const FDEffectEvent& Event);
	void EnqueueEvent(const FDEffectEvent& Event, bool bRequireGraveyardDestination);
	int32 DrainQueuedEvents();
	int32 DrainPendingEvents();
	void FireLeftField(const FDuelCard& Card);
	/** Asks for a choice/position step; true when the script was suspended or respliced. */
	bool ResolveStepOption(FDEffectContext& Context, bool& bOutSuspended);
	void SetReference(FDEffectContext& Context) const;
	TArray<FString> DeclareOptions(const FString& Mode) const;
	FString BestDeclaration(const FString& Mode, const TArray<FString>& Options, EDuelOwner Side) const;
	/** One entry per special operation that moves whole groups of cards. */
	/** Puts the looked-at cards back in the order their viewer picks, top card first. */
	void ArrangeDeckTop(const FDuelCard& Source, EDuelOwner DeckSide, const TArray<int32>& Remaining, const TArray<int32>& Ordered);
	/** Type and Attribute changes come before everything that reads them. */
	void ApplyIdentityOverrides(bool bTrapsNegated);
	/** One operation of a continuous script that changes a rule; false when it is not such an operation. */
	bool RegisterContinuousRule(const FString& Op, const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
		const FDuelCard& Subject);
	/** Operations with their own procedure; false when Op is not one of them. */
	bool ExecuteSpecialOperation(const FString& Op, const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context);
	void BecomeMonster(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context);
	void EquipToAttacker(const FDEffectContext& Context);
	void RecycleMonsters(const FDuelCard& Source);
	void RollDiceDuel(const FDuelCard& Source);
	void RollZoneDie(const FDuelCard& Source);
	void OfferRevival(const FDuelCard& Source);
	void LockZones(FDuelCard Source, bool bAnySide, int32 Count, bool bOptional);
	int32 EstimateSpecialOperation(const FString& Op, const TSharedPtr<FJsonObject>& Operation,
		const FDEffectContext& Context, bool& bOutKnown) const;
	bool ExecuteDeckOperation(const FString& Op, const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context);
	FString TriggerToString(EDEffectTrigger Trigger) const;
	EDEffectTrigger TriggerFromString(const FString& Value) const;
	FString CardName(const FDuelCard& Card) const;
	FString ZoneStringOf(const FDuelCard& Card) const;
	EDuelOwner Other(EDuelOwner Side) const;

	bool EvaluateCondition(const TSharedPtr<FJsonObject>& Condition, const FDuelCard& Subject,
		const FDuelCard& SourceCard, const FDEffectEvent& Event, bool bContinuousRegistration = false) const;
	/** The monster Source (or the monster it is equipped to) is battling in this event. */
	int32 BattleOpponentUid(const FDuelCard& Source, const FDEffectEvent& Event) const;
	/** The card a "$..." reference stands for; 0 when there is none. */
	int32 ResolveReference(const FString& Reference, const FDEffectContext& Context) const;
	bool EvaluateCustomCondition(const FString& Custom, const FDuelCard& Subject,
		const FDuelCard& SourceCard, const FDEffectEvent& Event) const;
	bool IsSourceAvailable(const FDEffectScript& Script, const FDuelCard& Source,
		const FDEffectEvent& Event) const;
	bool IsOncePerTurnBlocked(const FDEffectScript& Script, const FDuelCard& Source) const;
	void MarkUsed(const FDEffectScript& Script, const FDuelCard& Source);

	TArray<FDuelCard> CollectCandidates(const FString& Zone, const FDuelCard& SourceCard,
		const FDEffectEvent& Event) const;
	TArray<FDuelCard> CollectCardsInZone(const FString& Zone, EDuelOwner Side) const;
	TArray<FDuelCard> CollectAllCards() const;
	bool MatchesFilter(const FDuelCard& Candidate, const TSharedPtr<FJsonObject>& Filter,
		const FDuelCard& SourceCard, const FDEffectEvent& Event) const;

	bool ResolveScriptTarget(const FDEffectScript& Script, const FDuelCard& SourceCard,
		const FDEffectEvent& Event, TArray<int32>& OutUids, TArray<int32>& OutCandidateUids,
		bool& bOutNeedsPrompt, EDuelOwner& OutChooser, int32& OutMin, int32& OutMax, FString& OutPrompt) const;
	bool ResolveOperationTargets(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
		const FDuelCard& SourceCard, const FDEffectEvent& Event, TArray<int32>& OutUids) const;
	bool ResolveOperationTargetsOrDefault(const TSharedPtr<FJsonObject>& Operation,
		const FDEffectContext& Context, TArray<int32>& OutUids) const;
	bool CollectWholeZoneOperationTargets(const TSharedPtr<FJsonObject>& Operation,
		const FDuelCard& SourceCard, const FDEffectEvent& Event, TArray<int32>& OutUids) const;
	/** Everything a cost or operation's own { zone, filter, count } selector may take. */
	bool CollectStepOptions(const TSharedPtr<FJsonObject>& Step, const FDEffectContext& Context,
		TArray<int32>& OutUids, int32& OutMin, int32& OutMax) const;
	/** The picks for such a step: the stored choice, otherwise the best ranked cards. */
	/** Kycoo: this side cannot remove that card from play while it lies in a Graveyard. */
	bool IsBanishBlocked(const FDuelCard& Card, EDuelOwner Side) const;
	bool ResolveStepSelector(const TSharedPtr<FJsonObject>& Step, const FDEffectContext& Context,
		TArray<int32>& OutUids) const;
	/** Asks the player which cards a step takes.  True when the script is suspended (or was resumed). */
	/** Who picks the cards of one step: "chooser": "opponent" lets the other side do it. */
	EDuelOwner StepChooser(const TSharedPtr<FJsonObject>& Step, EDuelOwner Controller) const;
	bool RequestStepPick(const FDEffectContext& Context, const TSharedPtr<FJsonObject>& Step);
	bool ResolveCostTargets(const TSharedPtr<FJsonObject>& Cost, const FDEffectContext& Context,
		TArray<int32>& OutUids) const;

	/** The script has something to target and its costs can be paid. */
	bool CanBegin(const FDEffectScript& Script, const FDuelCard& SourceCard, const FDEffectEvent& Event) const;
	bool TryStartScript(const FDEffectScript& Script, const FDuelCard& SourceCard, const FDEffectEvent& Event);
	/** True when this player Trap should wait for a response window instead of firing. */
	bool ShouldDeferPlayerTrap(const FDEffectScript& Script, const FDuelCard& SourceCard) const;
	void ContinueAfterOptional(FDEffectContext Context, bool bActivate);
	void ContinueToTargets(FDEffectContext Context);
	void ContinueAfterTargets(FDEffectContext Context, const TArray<int32>& TargetUids);
	bool PayCosts(FDEffectContext& Context, FString& OutError);
	bool CanPayCost(const TSharedPtr<FJsonObject>& Cost, const FDEffectContext& Context, FString& OutError) const;
	/** Costs, then operations; re-entered after every player pick. */
	void ContinueScript(FDEffectContext Context);
	void FinishScript(const FDEffectContext& Context);

	FDEffectEvent MakeOwnEvent(const FDuelCard& Card, EDEffectTrigger Trigger) const;
	/** Condition, once-per-turn, targets and costs - everything but the source's zone. */
	bool CanStartScript(const FDEffectScript& Script, const FDuelCard& Card, const FDEffectEvent& Event) const;
	bool IsOnField(const FDuelCard& Card) const;
	bool IsHarmfulStep(const TSharedPtr<FJsonObject>& Step, const FDuelCard& Source) const;
	/** The step that decides what the script's main target is for. */
	TSharedPtr<FJsonObject> FindTargetStep(const FDEffectScript& Script) const;
	EDuelOwner SummonReceiver(const TSharedPtr<FJsonObject>& Step, const FDuelCard& Card, EDuelOwner Side) const;
	int32 ScorePick(const FDuelCard& Card, const TSharedPtr<FJsonObject>& Step, const FDuelCard& Source,
		EDuelOwner Chooser) const;
	/** Sorts candidates best first from the chooser's point of view. */
	void RankPicks(TArray<int32>& Uids, const TSharedPtr<FJsonObject>& Step, const FDuelCard& Source,
		EDuelOwner Chooser) const;
	TArray<int32> BestTargets(const FDEffectScript& Script, const FDuelCard& Card, const TArray<int32>& Candidates,
		EDuelOwner Chooser, int32 Min, int32 Max) const;
	int32 EstimateScript(const FDEffectScript& Script, const FDuelCard& Card, const FDEffectEvent& Event) const;
	int32 EstimateOperation(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context) const;
	int32 EstimateStepCost(const TSharedPtr<FJsonObject>& Cost, const FDEffectContext& Context) const;
	int32 EstimateEquip(const FDuelCard& Equip, const FDuelCard& Bearer) const;
	bool ExecuteOperation(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
		FString& OutError);

	bool ExecuteDraw(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteDiscard(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteSearch(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteMill(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	/** Remembers whose Deck a card is taken from; ShuffleOpened shuffles those Decks afterwards. */
	void NoteDeckOpened(int32 Uid, TSet<uint8>& Opened) const;
	void ShuffleOpened(const TSet<uint8>& Opened);
	bool ExecuteBanish(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteDestroy(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteSendToGrave(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteSummon(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, bool bSpecial, FString& OutError);
	bool ExecuteSet(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecutePosition(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteStatModifier(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, bool bAtk, FString& OutError);
	bool ExecuteDamageOrHeal(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, bool bHeal, FString& OutError);
	bool ExecuteCounter(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, bool bRemove, FString& OutError);
	bool ExecuteReturn(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteEquip(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteControl(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteFusion(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteRitual(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteReveal(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteShuffle(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteNegate(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteAttackLock(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteAttackDirectly(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecutePiercing(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteDestructionReplacement(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecutePositionLock(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteSpiritReturn(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteUnionEquip(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, bool bUnequip, FString& OutError);
	bool ExecuteInherentSummon(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, FString& OutError);
	bool ExecuteRandomOutcome(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context, bool bDie, FString& OutError);
	bool ExecuteOperationsList(const TArray<TSharedPtr<FJsonObject>>& Operations, const FDEffectContext& Context, FString& OutError);

	int32 ComputeDynamicAmount(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
		const FDuelCard& Subject) const;
	int32 CountZoneForOperation(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
		const FDuelCard& Subject, const FString& Zone, const TSharedPtr<FJsonObject>& Filter) const;
	int32 CountMatchingZoneCards(const FString& Zone, const FDuelCard& SourceCard,
		const FDEffectEvent& Event, const TSharedPtr<FJsonObject>& Filter) const;
	bool ApplyContinuousStat(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context,
		bool bAtk);
	bool ApplyContinuousRestriction(const TSharedPtr<FJsonObject>& Operation, const FDEffectContext& Context);
	void RegisterDestructionReplacement(int32 Uid, const FString& Mode, bool bContinuous);

	void ClearCardState(int32 Uid);
	/** Clears the marks RecomputeContinuous sets again from the cards in play. */
	void ResetContinuousMarks();
	void ProcessSelfDestructs();
	/** Applies a selector's "pick" (highest_atk) to the cards that passed its filter. */
	void NarrowPicks(const TSharedPtr<FJsonObject>& Selector, TArray<int32>& Uids) const;
	void ExpireLingering(EDuelOwner EndingSide, bool bBattlePhaseOnly);
	void ResetTurnRestrictions();
	bool HasContinuousStatScript(int32 CardId, EDEffectTrigger Trigger) const;
};
