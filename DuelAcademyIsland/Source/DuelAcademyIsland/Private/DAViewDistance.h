// Duel Academy Island - how far something is from whoever looks at it, and how often it has to move for that.

#pragma once

#include "Camera/PlayerCameraManager.h"
#include "CoreMinimal.h"
#include "Engine/EngineBaseTypes.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"

namespace DAView
{
	/** Distance (cm) from the first player's pawn or camera, whichever is nearer; 0 (= "near") while there is no pawn yet. */
	inline double Distance(const UWorld* World, const FVector& Point)
	{
		const APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
		const APawn* Pawn = PC ? PC->GetPawn() : nullptr;
		if (!Pawn)
		{
			return 0.0;
		}
		const double Away = FVector::Dist(Pawn->GetActorLocation(), Point);
		const APlayerCameraManager* Camera = PC->PlayerCameraManager;
		return Camera ? FMath::Min(Away, FVector::Dist(Camera->GetCameraLocation(), Point)) : Away;
	}

	/** Seconds between two updates at a distance: every frame up to Near, 30 a second up to twice that, then 15. */
	inline float MoveInterval(double Away, double Near)
	{
		return Away <= Near ? 0.f : Away <= Near * 2.0 ? 1.f / 30.f : 1.f / 15.f;
	}

	/** Set how often something ticks. The engine is only told when it changes, and does not sit out the old pause first. */
	inline void SetInterval(FTickFunction& Tick, float Seconds)
	{
		if (Tick.TickInterval != Seconds)
		{
			Tick.UpdateTickIntervalAndCoolDown(Seconds);
		}
	}
}
