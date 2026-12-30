// The duel screen is not in this host (Tools/tests/duel has it): what the world's sources name of it, and a loud failure
// for whoever calls it.
#pragma once
#include "WorldShim.h"
#include "DADeckLogic.h"
#include "DADuelEngine.h"

class ADAHUD;
class FDADuelUI
{
	[[noreturn]] static void Absent() { throw std::string("the duel screen (FDADuelUI) is not in this host"); }
public:
	explicit FDADuelUI(ADAHUD*) { Absent(); }
	static constexpr int32 DeckSelectPageSize = 4;
	static int32 DeckSelectPageCount(int32) { Absent(); }
	static int32 DeckSelectPageFirstDeck(int32) { Absent(); }
	static bool ComputeStoryDuelClosedWithoutResult(bool, bool, bool) { Absent(); }
	bool WasDeckSelectClosedWithoutResult() const { Absent(); }
	void OpenDeckSelect(const FString& = FString(), const FString& = FString(), const FString& = FString(), const FString& = FString(), bool = true) { Absent(); }
	bool IsOpen() const { Absent(); }
	void CloseDuel() { Absent(); }
	void DebugSetStoryOwnedDuel(bool) { Absent(); }
};
