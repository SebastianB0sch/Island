// Duel Academy Island - developer harness: a camera tour of the island, driven by a JSON shot list.

#pragma once

#include "CoreMinimal.h"
#include "Containers/Ticker.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "DATourSubsystem.generated.h"

class ACameraActor;

/** One stop of the tour. Positions in cm, world space. */
struct FDATourShot
{
	FString Name;
	FVector Location = FVector::ZeroVector;
	float Yaw = 0.f;
	float Pitch = 0.f;
	float Fov = 75.f;
	/** Time of day for the shot; negative keeps the previous one. */
	float Hour = -1.f;
	/** Location.Z is measured from the ground (or the water, whichever is higher) instead of from Z = 0. */
	bool bAboveGround = false;
	/** Frames to let shadows, Lumen and temporal AA settle before the first picture. */
	int32 SettleFrames = 90;
	/** Pictures taken, and the frames between them (a burst shows waves and strides). */
	int32 Burst = 1;
	int32 Interval = 4;
	/** "walk", "jog" or "sprint": the player runs along MoveYaw from Location, filmed from the side.
	 *  "talk": the player stands there facing MoveYaw and speaks, filmed close at the height of the face.
	 *  "view": the player stands or swims there, seen through his own camera along MoveYaw and Pitch. */
	FString Gait;
	float MoveYaw = 0.f;
	/** Camera distance from the player in a gait shot (cm). */
	float FollowDistance = 420.f;
};

/**
 * `-DATour=<shots.json> [-DATourOut=<folder>]` visits every shot of the list, saves one PNG per picture
 * (<name>.png, or <name>_00.png ... for a burst) and exits; status 0 when every picture was requested.
 * Run it with `-benchmark -fps=30` so a loaded machine changes how long the tour takes, not what it shows.
 * Development-only, like the other -DA* harnesses. Shot lists live in Tools/tour/.
 */
UCLASS()
class DUELACADEMYISLAND_API UDATourSubsystem : public UGameInstanceSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;

private:
	bool Tick(float DeltaSeconds);
	bool LoadShots(const FString& Path);
	void BeginShot(const FDATourShot& Shot);
	void UpdateGait(const FDATourShot& Shot);
	float SurfaceZ(const FVector& Location) const;

	TArray<FDATourShot> Shots;
	FString OutDir;
	int32 ShotIndex = -1;
	int32 Frame = 0;
	TArray<double> FrameTimes;
	double LastFrameTime = 0.0;
	int32 WarmupFrames = 240;
	int32 Requested = 0;
	double GaitStart = 0.0;
	FVector GaitStartLocation = FVector::ZeroVector;
	TWeakObjectPtr<ACameraActor> Camera;
	FTSTicker::FDelegateHandle TickerHandle;
};
