// Stand-in for Public/DAMusicSubsystem.h.
#pragma once

#include "UnrealShim.h"

class UDAMusicSubsystem : public UGameInstanceSubsystem
{
public:
	static UDAMusicSubsystem* Get(const UObject*) { static UDAMusicSubsystem S; return &S; }
	void PlayCue(const TCHAR*, float) {}
	void SetAutoMode(float) {}
};
