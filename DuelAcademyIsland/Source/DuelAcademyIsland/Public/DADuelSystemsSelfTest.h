// Duel Academy Island - duel system self-test (see the .cpp).

#pragma once

#include "CoreMinimal.h"

class UCardDatabaseSubsystem;

namespace DADuelSystemsSelfTest
{
	/** Fusion and Ritual procedures, turn order, battle rules and opponent AI; Check(bPassed, Name) records each result. */
	DUELACADEMYISLAND_API void Run(UCardDatabaseSubsystem* Database, TFunctionRef<void(bool, const FString&)> Check);
}
