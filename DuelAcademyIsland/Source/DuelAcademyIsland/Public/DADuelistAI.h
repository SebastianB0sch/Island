// Duel Academy Island - data-driven duelist AI policy.
//
// FDuelEngine plays the AI turns itself and reads the profile weights through
// FDuelEngine::SetAiProfile. This class is a separate, deterministic policy:
//
//   FDAAIDuelSnapshot + FDAIDuelistAI::ChooseAction() -> FDAAIDecision
//
// It is covered by the self-tests but does not decide moves in a duel.

#pragma once

#include "CoreMinimal.h"
#include "DACardRecords.h"
#include "DAOpponentSubsystem.h"
#include "DADuelistAI.generated.h"

class UCardDatabaseSubsystem;

UENUM(BlueprintType)
enum class EDAAIStrategy : uint8
{
	Beatdown,
	Burn,
	Stall,
	Fusion,
	Ritual,
	Control,
	Draw,
	Goblin,
	Machine,
	Fairy,
	Dragon,
	Warrior,
	Beast,
	Insect,
	Rock,
	Spellcaster,
	Aquatic,
	Cyber,
	Ojama,
	AncientGear,
	Amazoness,
	Copycat,
	Toon,
	Dinosaur,
	Shadow,
	Exodia,
	ExamStall,
	Unknown
};

/** Minimal, engine-agnostic snapshot. A04 can fill this from FDuelSide. */
USTRUCT(BlueprintType)
struct FDAAIDuelSnapshot
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	int32 TurnNumber = 0;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	int32 PlayerLp = 8000;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	int32 OpponentLp = 8000;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	TArray<int32> HandCardIds;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	TArray<int32> OwnMonsterIds;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	TArray<int32> OpponentMonsterIds;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	TArray<int32> OwnSpellTrapIds;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	bool bBattlePhase = false;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	bool bCanAttackDirectly = false;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	bool bNormalSummonUsed = false;
};

UENUM(BlueprintType)
enum class EDAAIAction : uint8
{
	None,
	NormalSummon,
	SetMonster,
	ActivateSpell,
	SetSpellTrap,
	ActivateTrap,
	ActivateEffect,
	Attack,
	DirectAttack,
	ChangePosition,
	EndTurn
};

USTRUCT(BlueprintType)
struct FDAAIDecision
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	EDAAIAction Action = EDAAIAction::None;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	int32 CardId = 0;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	int32 TargetCardId = 0;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	int32 Score = 0;

	UPROPERTY(BlueprintReadOnly, Category = "AI")
	FString Reason;
};

/**
 * Deterministic policy used by the roster's AI profiles. It scores cards and
 * picks one abstract action; the engine adapter is responsible for legality,
 * targeting prompts and actually executing the action.
 */
class DUELACADEMYISLAND_API FDAIDuelistAI
{
public:
	FDAIDuelistAI();

	void Configure(const FDAIProfileDef& InProfile, int32 InSeed = 0);
	void SetCardDatabase(const UCardDatabaseSubsystem* InDatabase) { Database = InDatabase; }

	const FDAIProfileDef& GetProfile() const { return Profile; }
	EDAAIStrategy GetStrategy() const { return Strategy; }
	bool IsConfigured() const { return bConfigured; }

	/** Card value from the profile's perspective (not a rules-engine legality check). */
	int32 ScoreCard(const FCardRecord& Card) const;

	/** One abstract decision for the supplied snapshot. Returns None/EndTurn when no play is sensible. */
	FDAAIDecision ChooseAction(const FDAAIDuelSnapshot& Snapshot) const;

	bool ShouldAttack(const FDAAIDuelSnapshot& Snapshot, int32 AttackerCardId, int32 TargetCardId, bool bDirect) const;
	bool ShouldSetTrap(const FDAAIDuelSnapshot& Snapshot) const;

	float GetWeight(const FString& Key, float Default = 0.5f) const;
	int32 GetThreshold(const FString& Key, int32 Default) const;

	static EDAAIStrategy StrategyFromString(const FString& StrategyId);

private:
	int32 StrategyBonus(const FCardRecord& Card) const;

	FDAIProfileDef Profile;
	EDAAIStrategy Strategy = EDAAIStrategy::Beatdown;
	const UCardDatabaseSubsystem* Database = nullptr;
	bool bConfigured = false;
};
