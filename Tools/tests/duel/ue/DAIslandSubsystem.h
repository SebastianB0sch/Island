// Stand-in for Public/DAIslandSubsystem.h: remembers the messages the duel UI pushes.
#pragma once

#include "DAHUD.h"
#include "DATypes.h"

class UDAIslandSubsystem : public UGameInstanceSubsystem
{
public:
	TArray<FDAMessage> Messages;
	static UDAIslandSubsystem* Get(const UObject*) { static UDAIslandSubsystem S; return &S; }
	void PushMessage(const FDAMessage& M) { Messages.Add(M); }
	void PlayUISound(const TCHAR*, float) {}
};
