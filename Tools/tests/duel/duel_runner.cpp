// Command-line host for the shipped duel engine; see build.py.
//
//   duel_runner --content <Content dir> rules | effects | puzzles | selftest [N] | interactive [N] | stress [N]

#include "DADuelEngine.h"
#include "DADuelRulesSelfTest.h"
#include "DAEffectRuntimeSelfTest.h"
#include "DAOpponentSubsystem.h"
#include "DAPuzzleSelfTest.h"

int main(int Argc, char** Argv)
{
	std::vector<std::string> Args(Argv + 1, Argv + Argc);
	if (Args.size() < 3 || Args[0] != "--content")
	{
		std::fprintf(stderr, "usage: duel_runner --content <dir> <suite> [N]\n");
		return 2;
	}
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
	if (Suite == "selftest") return Text(FDuelEngine::RunSelfTest(&Database, N > 0 ? N : 200));
	if (Suite == "interactive") return Text(FDuelEngine::RunInteractiveSelfTest(&Database, N > 0 ? N : 100));
	if (Suite == "stress") return Text(FDuelEngine::RunInteractiveSelfTest(&Database, N > 0 ? N : 100, true));
	std::fprintf(stderr, "unknown suite '%s'\n", Suite.c_str());
	return 2;
}
