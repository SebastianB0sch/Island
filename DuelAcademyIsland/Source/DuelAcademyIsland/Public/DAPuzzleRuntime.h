// Duel Academy Island - puzzle data loader and deterministic in-engine replay.
//
// A07 owns the JSON in Content/Data/Puzzles.  This file is the small adapter
// between that JSON and A04's FDuelScenario/FDuelEngine APIs.  It deliberately
// contains no puzzle-specific hard-coded logic: the authored solution steps are
// the only script that is executed.

#pragma once

#include "CoreMinimal.h"
#include "DADuelRules.h"

class FDuelEngine;
class UCardDatabaseSubsystem;

/** One authored solution step.  Unsupported actions are errors, never skips. */
struct FDAPuzzleSolutionStep
{
	FString Action;
	int32 CardId = 0;
	TArray<int32> TributeCardIds;
	int32 AttackerCardId = 0;
	int32 TargetCardId = 0;
	bool bTargetDirect = false;
	FString Position;
	/** Names used instead of ids where a card has none (Tokens). */
	FString AttackerName;
	FString TargetName;
	/**
	 * Answers to the questions this step raises.  Each names cards (by id, or "foe:<id>" for a card the
	 * opponent controls) or part of an option's label, and serves the first question that offers all of it.
	 * A question without an answer here gets its default (Attack Position for a summoned monster); an answer goes unused when the engine has nothing
	 * to ask because only one choice exists.
	 */
	TArray<TArray<FString>> Choose;
};

/** Parsed P001..P100 record, including the fixed board and the authored line. */
struct FDAPuzzleDefinition
{
	FString Id;
	FString Title;
	FString Objective;
	FString Opponent;
	FString Template;
	int32 Level = 0;
	int32 PlayerLp = 0;
	int32 OpponentLp = 0;
	int32 Seed = 0;
	int32 TurnLimit = 0;
	int32 TimeLimitSeconds = 0;
	int32 RewardDp = 0;
	bool bEngineReady = false;

	TArray<int32> PlayerHand;
	TArray<int32> PlayerDeck;
	TArray<int32> PlayerGraveyard;
	TArray<int32> PlayerExtra;
	TArray<int32> OpponentHand;
	TArray<int32> OpponentDeck;
	TArray<int32> OpponentGraveyard;
	TArray<int32> OpponentExtra;

	TArray<FDuelScenarioCard> PlayerField;
	TArray<FDuelScenarioCard> OpponentField;
	TArray<FDAPuzzleSolutionStep> Solution;
};

/** Result of replaying one authored puzzle through the real duel engine. */
struct FDAPuzzleReplayResult
{
	bool bStarted = false;
	bool bWon = false;
	int32 StepsExecuted = 0;
	int32 PlayerLp = 0;
	int32 OpponentLp = 0;
	int32 PlayerTurns = 0;
	FString Error;
	TArray<FString> StepLog;
	/** What the duel itself reported, for whoever has to find out why a line fails. */
	TArray<FString> DuelLog;
};

class DUELACADEMYISLAND_API FDAPuzzleRuntime
{
public:
	/** The options with which a step's answers serve this question (used once each); empty when it gets its default. */
	static TArray<int32> PickAnswer(const class FDuelEngine& Duel, const struct FDuelChoiceRequest& Request, TArray<TArray<FString>>& Answers);

	/** Loads one puzzle file.  Returns false with a detailed OutError on bad JSON. */
	static bool LoadPuzzleFile(const FString& Path, FDAPuzzleDefinition& OutPuzzle, FString& OutError);

	/**
	 * Loads every P*.json in Directory in deterministic filename order.
	 * OutPuzzles is reset first; on failure it is left empty rather than
	 * partially populated.  Duplicate puzzle ids are rejected.
	 */
	static bool LoadPuzzleDirectory(const FString& Directory, TArray<FDAPuzzleDefinition>& OutPuzzles, FString& OutError);

	/**
	 * Loads one puzzle by its plain file stem.  Unsafe ids (separators, parent
	 * components, non-slug characters) are rejected before touching the file
	 * system, so callers never need to concatenate Content paths themselves.
	 */
	static bool LoadPuzzleById(const FString& PuzzleId, FDAPuzzleDefinition& OutPuzzle, FString& OutError);

	/** Builds the fixed board consumed by FDuelEngine::StartScenario. */
	static bool BuildScenario(const FDAPuzzleDefinition& Puzzle, FDuelScenario& OutScenario, FString& OutError);

	/**
	 * Starts the authored scenario and executes every solution step through the
	 * engine.  A puzzle passes only when the player wins on the final step.
	 *
	 * Replay owns no profile, save or reward state: it creates a transient duel,
	 * validates the authored line and returns.  Callers must grant the puzzle
	 * reward exactly once on the successful transition (never from Replay).
	 */
	static bool Replay(UCardDatabaseSubsystem* Database, const FDAPuzzleDefinition& Puzzle,
		FDAPuzzleReplayResult& OutResult, FString& OutError);

	/**
	 * Convenience wrapper used by the exam suite for the authored timed puzzle.
	 * PuzzleId must be a plain file stem (letters, digits, '_' or '-'); path
	 * separators and parent-directory components are rejected.
	 */
	static bool ReplayById(UCardDatabaseSubsystem* Database, const FString& PuzzleId,
		FDAPuzzleReplayResult& OutResult, FString& OutError);
};
