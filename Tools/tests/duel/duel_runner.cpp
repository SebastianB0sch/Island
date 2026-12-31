// Command-line host for the shipped duel engine; see build.py.
//
//   duel_runner --content <Content dir> rules | effects | puzzles | exams | economy | automation | reload | selftest [N] | interactive [N] | stress [N] | coverage [N] [card id] | replay [folder [puzzle id]] | arena [N] [trait=value] | ui [N] [frame dir]
//
// ui and coverage take a share of the work as the last argument: "ui 60 0/3", "ui 60 1/3", "ui 60 2/3".
// ui deals by the clock and prints its seed when a check fails; DUEL_SEED=<seed> deals the same again.

#include "DADuelEngine.h"
#include "DACalendarSubsystem.h"
#include "DACardArtSubsystem.h"
#include "DACharacterPortraitSubsystem.h"
#include "DADeckLogic.h"
#include "DADuelRulesSelfTest.h"
#include "DAEconomyTests.h"
#include "DAEffectRuntime.h"
#include "DAEffectRuntimeSelfTest.h"
#include "DAExamSelfTest.h"
#include "DAExamSubsystem.h"
#include "DAInventorySubsystem.h"
#include "DAOpponentSubsystem.h"
#include "DAProfileSubsystem.h"
#include "DAPuzzleRuntime.h"
#include "DAPuzzleSelfTest.h"
#include "DAShopSubsystem.h"
#include "DAStorySubsystem.h"
#include "DATitleSystem.h"

/** Creates a subsystem the way the game instance does. */
template <class T> T* Start(FSubsystemCollectionBase& Collection)
{
	static T Subsystem;
	UGameInstance::Register(&Subsystem);
	Subsystem.Initialize(Collection);
	return &Subsystem;
}

int RunDuelUi(int32 Games, const char* FrameDir, int32 Share, int32 Of);
int RunArena(UCardDatabaseSubsystem* Database, const UDAOpponentSubsystem* Opponents, int32 Deals, const std::string& Tested);
/** Replays every puzzle of a folder and lets the AI try it: a puzzle that falls to ordinary play is none. */
int RunPuzzles(UCardDatabaseSubsystem* Database, const std::string& Folder, const std::string& Only)
{
	TArray<FDAPuzzleDefinition> Puzzles;
	FString Error;
	if (!FDAPuzzleRuntime::LoadPuzzleDirectory(FString(Folder), Puzzles, Error))
	{
		std::printf("%s\n", *Error);
		return 1;
	}
	int Failed = 0;
	int Easy = 0;
	for (const FDAPuzzleDefinition& Puzzle : Puzzles)
	{
		if (!Only.empty() && Only != *Puzzle.Id) continue;
		FDAPuzzleReplayResult Result;
		Error.Reset();
		const bool bWon = FDAPuzzleRuntime::Replay(Database, Puzzle, Result, Error);
		FDuelScenario Scenario;
		FString Ignored;
		const bool bEasy = FDAPuzzleRuntime::BuildScenario(Puzzle, Scenario, Ignored)
			&& FDuelEngine::PlayAiDuel(Database, Scenario, FDuelAiProfile(), FDuelAiProfile()) > 0;
		std::printf("%s %s damage=%d easy=%d %s\n", *Puzzle.Id, bWon ? "WIN" : "FAIL", Puzzle.OpponentLp - Result.OpponentLp, bEasy, *Error);
		if (!Only.empty()) for (const FString& Line : Result.DuelLog) std::printf("    %s\n", *Line);
		Failed += !bWon;
		Easy += bEasy;
	}
	std::printf("Puzzles: %d, %d not solved by their solution, %d solved by ordinary play\n", Puzzles.Num(), Failed, Easy);
	return Failed == 0 ? 0 : 1;
}

int RunCoverage(UCardDatabaseSubsystem* Database, int32 Games, int32 OnlyCard, int32 Share, int32 Of);

void StartCampus(FSubsystemCollectionBase& Collection)
{
	Start<UDASaveSubsystem>(Collection);
	Start<UDACalendarSubsystem>(Collection);
	Start<UDATitleSystem>(Collection);
	Start<UDAProfileSubsystem>(Collection)->InitializeNewGame("Test Student");
	Start<UDAStorySubsystem>(Collection);
	Start<UDAShopSubsystem>(Collection);
	Start<UDAInventorySubsystem>(Collection);
	Start<UDADeckLogic>(Collection);
	Start<UCardArtSubsystem>(Collection);
	Start<UCharacterPortraitSubsystem>(Collection);
}

int RunEconomy(UCardDatabaseSubsystem* Database)
{
	const UGameInstance* Game = UGameInstance::Get();
	int32 Failures = 0;
	const FString Summary = DAEconomyTests::Run(Game->GetSubsystem<UDAInventorySubsystem>(),
		Game->GetSubsystem<UDAShopSubsystem>(), Game->GetSubsystem<UDADeckLogic>(), Database, &Failures);
	TArray<FString> Lines;
	Summary.ParseIntoArray(Lines, "\n");
	for (const FString& Line : Lines)
	{
		if (Line.StartsWith("FAIL") || Line.StartsWith("RESULT")) std::printf("%s\n", *Line);
	}
	return Failures == 0 && Summary.Contains("RESULT") ? 0 : 1;
}

/** The DuelAcademy.* automation tests of the opponent, puzzle and exam subsystems. */
int RunAutomation()
{
	int Failed = 0;
	for (FAutomationTestBase* Test : FAutomationTestBase::All())
	{
		const bool bOk = Test->RunTest("") && Test->Failures == 0;
		std::printf("%s %s (%d checks)\n", bOk ? "PASS" : "FAIL", *Test->Name, Test->Checks);
		Failed += !bOk;
	}
	return Failed || FAutomationTestBase::All().empty() ? 1 : 0;
}

/** All duels share the parsed card scripts: nothing one duel loads may reach another, and the editor must notice edits. */
int RunReload(UCardDatabaseSubsystem* Database)
{
	int Failed = 0;
	const auto Check = [&Failed](bool b, const char* What) { if (!b) { ++Failed; std::printf("FAIL %s\n", What); } };
	const auto Script = [](int32 Card, const char* Id)
	{
		return FString::Printf("{\"card_id\":%d,\"scripts\":[{\"id\":\"%s\",\"trigger\":\"on_activate\",\"operations\":[{\"op\":\"gain_lp\",\"amount\":1}]}]}", Card, Id);
	};
	const FString Shipped = FPaths::Content(), Mine = FPaths::ProjectSavedDir() / "Reload", Folder = Mine / "Data/Effects/scripts";
	IFileManager::Get().DeleteDirectory(*Mine, false, true);
	IFileManager::Get().MakeDirectory(*Folder, true);
	const int32 ShippedCards = FDuelEngine(Database, 1).GetEffectRuntime()->GetLoadedCardCount();
	FPaths::Content() = Mine + "/";
	FFileHelper::SaveStringToFile(Script(9001, "first"), *(Folder / "9001.json"));

	FDuelEngine First(Database, 1);
	Check(ShippedCards > 1 && First.GetEffectRuntime()->GetLoadedCardCount() == 1, "another folder has its own scripts");
	Check(First.GetEffectRuntime()->GetScriptId(9001, 0) == "first", "the script of the folder is loaded");
	FString Error;
	Check(First.GetEffectRuntime()->LoadScriptJsonText(Script(9002, "guest"), Error) && First.GetEffectRuntime()->HasScript(9002), "a duel takes a script of its own");
	Check(!FDuelEngine(Database, 1).GetEffectRuntime()->HasScript(9002), "a script loaded into one duel stays there");

	FFileHelper::SaveStringToFile(Script(9001, "rewritten"), *(Folder / "9001.json"));
	Check(FDuelEngine(Database, 1).GetEffectRuntime()->GetScriptId(9001, 0) == "first", "a packaged game reads its scripts once");
	GIsEditor = true;
	Check(FDuelEngine(Database, 1).GetEffectRuntime()->GetScriptId(9001, 0) == "rewritten", "the editor sees a script that was saved again");
	FFileHelper::SaveStringToFile(Script(9003, "added"), *(Folder / "9003.json"));
	Check(FDuelEngine(Database, 1).GetEffectRuntime()->HasScript(9003), "the editor sees a new script");
	GIsEditor = false;
	Check(First.GetEffectRuntime()->GetScriptId(9001, 0) == "first", "a duel keeps the scripts it began with");

	FFileHelper::SaveStringToFile("{ broken", *(Folder / "9004.json"));
	GIsEditor = true;
	FDuelEngine Partly(Database, 1);
	GIsEditor = false;
	Check(Partly.GetEffectRuntime()->HasScript(9001) && !Partly.GetEffectRuntime()->HasScript(9004), "a broken file costs only its own card");

	FPaths::Content() = Shipped;
	Check(FDuelEngine(Database, 1).GetEffectRuntime()->GetLoadedCardCount() == ShippedCards, "the shipped scripts are back");
	IFileManager::Get().DeleteDirectory(*Mine, false, true);
	std::printf("Script reload: %d failed\n", Failed);
	return Failed == 0 ? 0 : 1;
}

int main(int Argc, char** Argv)
{
	std::vector<std::string> Args(Argv + 1, Argv + Argc);
	if (Args.size() < 3 || Args[0] != "--content")
	{
		std::fprintf(stderr, "usage: duel_runner --content <dir> <suite> [N]\n");
		return 2;
	}
	// "coverage 4 0/3": the first third of the work, for running the suite on several cores.
	int32 Share = 0, Of = 1;
	char Rest = 0;
	if (std::sscanf(Args.back().c_str(), "%d/%d%c", &Share, &Of, &Rest) == 2)
	{
		Args.pop_back();
		if (Args.size() < 3 || Share < 0 || Share >= Of || (Args[2] != "ui" && Args[2] != "coverage"))
		{
			std::fprintf(stderr, "only ui and coverage are played in shares, 0/N to N-1/N\n");
			return 2;
		}
	}
	else Share = 0, Of = 1;
	FPaths::Content() = FString(Args[1]) + "/";
	const std::string Suite = Args[2];
	const int32 N = Args.size() > 3 ? std::atoi(Args[3].c_str()) : 0;

	FSubsystemCollectionBase Collection;
	UCardDatabaseSubsystem Database;
	Database.Initialize(Collection);
	UGameInstance::Register(&Database);
	UDAOpponentSubsystem Opponents;
	Opponents.Initialize(Collection);
	UGameInstance::Register(&Opponents);
	if (!Database.IsLoaded())
	{
		std::fprintf(stderr, "card database: %s\n", *Database.GetLoadError());
		return 2;
	}

	// Several checks feed the engine bad input on purpose; its warnings are not failures.
	FShimLog::Quiet() = std::getenv("DUEL_SHIM_VERBOSE") == nullptr;
	const auto Report = [](const auto& R)
	{
		for (const FString& Line : R.Lines)
		{
			if (Line.StartsWith("FAIL")) std::printf("%s\n", *Line);
		}
		std::printf("%s\n", *R.ToSummary());
		return R.AllPassed() ? 0 : 1;
	};
	const auto Text = [](const FString& Summary)
	{
		std::printf("%s\n", *Summary);
		return Summary.Contains("RESULT PASS") ? 0 : 1;
	};
	if (Suite == "rules") return Report(FDuelRulesSelfTest::Run(&Database));
	if (Suite == "effects") return Report(FDAEffectRuntimeSelfTest::Run(&Database));
	if (Suite == "puzzles") return Report(FDAPuzzleSelfTest::Run(&Database));
	if (Suite == "exams") return Report(FDAExamSelfTest::Run(&Database));
	if (Suite == "economy" || Suite == "ui") StartCampus(Collection);
	if (Suite == "economy") return RunEconomy(&Database);
	if (Suite == "ui")
	{
		// A new game owns the cards of its default Decks (ADAHUD does this).
		const UGameInstance* Game = UGameInstance::Get();
		Game->GetSubsystem<UDAInventorySubsystem>()->GrantStarterCollection(Game->GetSubsystem<UDADeckLogic>()->GetDefaultStarterCards());
	}
	if (Suite == "ui") return RunDuelUi(N > 0 ? N : 40, Args.size() > 4 ? Args[4].c_str() : nullptr, Share, Of);
	if (Suite == "automation") return RunAutomation();
	if (Suite == "selftest") return Text(FDuelEngine::RunSelfTest(&Database, N > 0 ? N : 200));
	if (Suite == "interactive") return Text(FDuelEngine::RunInteractiveSelfTest(&Database, N > 0 ? N : 100));
	if (Suite == "coverage") return RunCoverage(&Database, N > 0 ? N : 300, Args.size() > 4 ? std::atoi(Args[4].c_str()) : 0, Share, Of);
	if (Suite == "reload") return RunReload(&Database);
	if (Suite == "replay") return RunPuzzles(&Database, Args.size() > 3 ? Args[3] : Args[1] + "/Data/Puzzles", Args.size() > 4 ? Args[4] : "");
	if (Suite == "arena") return RunArena(&Database, &Opponents, N > 0 ? N : 500, Args.size() > 4 ? Args[4] : "plan=0");
	if (Suite == "stress") return Text(FDuelEngine::RunInteractiveSelfTest(&Database, N > 0 ? N : 100, true));
	std::fprintf(stderr, "unknown suite '%s'\n", Suite.c_str());
	return 2;
}
