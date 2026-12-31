// Duel Academy Island - how much of the graphics card the game may use.
//
// The engine starts every game at "Epic" in every group and at the full resolution of the screen, whatever the machine.
// Four levels of our own instead, chosen in the PDA's options. The choice belongs to the machine and is kept in
// GameUserSettings.ini, not in the save game.

#pragma once

#include "CoreMinimal.h"

enum class EDAGraphics : uint8
{
	Performance,
	Balanced,
	High,
	Native
};

namespace DAGraphics
{
	/** Names for the options, in the order of EDAGraphics. */
	DUELACADEMYISLAND_API const TArray<FString>& Names();

	/** The chosen level: -DAGraphics=High on the command line, else what the player chose, else Balanced. */
	DUELACADEMYISLAND_API EDAGraphics Get();

	/** Remembers and applies a level. */
	DUELACADEMYISLAND_API void Set(EDAGraphics Level);

	/** Applies the chosen level; again whenever the window changes its size. Called when the game starts. */
	DUELACADEMYISLAND_API void Start();

	/** Percent of the screen's rows and columns that are drawn; the temporal upscaler makes the rest. */
	DUELACADEMYISLAND_API float ScreenPercentage(EDAGraphics Level, int32 ScreenRows);
}
