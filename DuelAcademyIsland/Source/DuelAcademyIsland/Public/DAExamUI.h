// Duel Academy Island - monthly exam screen (Canvas).
//
// UDAExamSubsystem owns selection, answers, scoring, phases and outcomes. This
// screen displays questions/objectives/result payloads and forwards input to
// SubmitWrittenAnswer / FinishWritten / BeginTimed / SubmitTimedResult /
// BeginPractical / FinishPractical / FinishExam.

#pragma once

#include "CoreMinimal.h"
#include "DAExamSubsystem.h"
#include "DAUIScreen.h"

DECLARE_MULTICAST_DELEGATE(FDAExamUIClosedSignature);

struct FDuelResultStats;

class FDAExamUI : public FDAUIScreen
{
public:
	explicit FDAExamUI(ADAHUD* InOwner);
	virtual ~FDAExamUI() override;

	/** MonthIndex is 1..12; 0 asks the calendar for the current school month. */
	void Open(int32 InMonthIndex = 0, int32 Seed = 0);
	void Close();
	bool IsOpen() const { return bOpen; }

	void Update(float DeltaSeconds);
	virtual void Draw(UCanvas* InCanvas) override;

	// Test/automation helpers. They call only UDAExamSubsystem APIs.
	void DebugAnswerAllWritten();
	void DebugResolveTimed(bool bSolved = true);
	void DebugFinishPractical();
	void DebugCompleteExam();
	/** Begins the timed section and launches the real puzzle duel (no submission). */
	bool DebugStartTimedDuel();

	const FDAExamResult& GetResult() const { return Result; }
	bool HasResult() const;
	int32 GetMonthIndex() const { return MonthIndex; }
	bool IsTimedDuelActive() const { return bTimedDuelActive; }
	bool IsPracticalDuelActive() const { return bPracticalDuelActive; }

	FDAExamUIClosedSignature OnClosed;

private:
	enum class EPanel : uint8
	{
		Written,
		WrittenDone,
		Timed,
		Practical,
		Result,
		Error
	};

	UDAExamSubsystem* GetExam() const;
	void SyncPanelFromPhase();
	void SubmitAnswer(int32 AnswerIndex);
	void StartTimed();
	void LaunchTimedDuel();
	void PollTimedDuel();
	void CancelTimedDuel();
	void FinishTimedResult(bool bSolved, int32 TurnsUsed, float SecondsUsed);
	void RestoreExamInputMode();
	void StartPractical();
	void LaunchPracticalDuel();
	void PollPracticalDuel();
	/** Scores what the player showed in the practical duel and closes the section. */
	void RecordPracticalDuel(const FDuelResultStats& Stats);
	void FinishPracticalAndResult();
	void HandleClickAtMouse();
	void HandleHit(const FDAUIHitTarget& Hit);
	void SetStatus(const FString& Message, bool bError = false);

	FString GetPracticalOpponentName() const;
	FString GetMonthLabel() const;
	FString GetPhaseLabel() const;
	FString GetTimerLabel() const;
	FString GetGradeLabel() const;
	int32 GetOptionCount() const;

	/**
	 * U5: shared written-panel layout so the drawn option stack and the
	 * keyboard/click selection use one budget. Reserves the seam above the
	 * pinned SUBMIT/ANSWERED row (other panels keep ClipY - 200S) and drops
	 * option rows that would run under it.
	 */
	void ComputeWrittenOptionLayout(float& OutOptionsTop, int32& OutVisibleCount) const;

	void DrawHeader();
	void DrawWritten();
	void DrawWrittenDone();
	void DrawTimed();
	void DrawPractical();
	void DrawResult();
	void DrawError();
	void DrawFooter();
	void DrawStatus();
	void DrawOption(const FString& Label, int32 Index, float X, float Y, float W, float H, bool bSelected);
	void DrawButton(const FString& Label, const FString& Action, float X, float Y, float W, float H,
		bool bEnabled = true);

	UDAExamSubsystem* Exam = nullptr;
	EPanel Panel = EPanel::Written;
	int32 MonthIndex = 1;
	int32 AnswerSelection = 0;
	int32 HoveredAnswer = INDEX_NONE;
	bool bOpen = false;
	bool bOutcomeApplied = false;
	bool bTimedDuelActive = false;
	bool bPracticalDuelActive = false;
	FString TimedDuelToken;
	int32 TimedTurnLimit = 0;
	int32 TimedTimeLimit = 0;

	float Elapsed = 0.f;
	float StatusTime = 0.f;
	FString StatusMessage;
	bool bStatusError = false;

	FDAExamResult Result;
};
