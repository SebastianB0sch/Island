// Duel Academy Island - developer harness: a camera tour of the island, driven by a JSON shot list.

#include "DATourSubsystem.h"

#include "DAAvatarComponent.h"

#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "DAHUD.h"
#include "DAIslandManager.h"
#include "DAIslandSubsystem.h"
#include "DAStudentCharacter.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "GameFramework/PlayerController.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformTime.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UnrealClient.h"

DEFINE_LOG_CATEGORY_STATIC(LogDATour, Log, All);

void UDATourSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);

	FString ListPath;
	if (!FParse::Value(FCommandLine::Get(), TEXT("DATour="), ListPath))
	{
		return;
	}
	if (!FParse::Value(FCommandLine::Get(), TEXT("DATourOut="), OutDir))
	{
		OutDir = FPaths::Combine(FPaths::ProjectSavedDir(), TEXT("Tour"));
	}
	OutDir = FPaths::ConvertRelativePathToFull(OutDir);
	if (!LoadShots(ListPath))
	{
		UE_LOG(LogDATour, Error, TEXT("DATour: no shots in '%s'"), *ListPath);
		FPlatformMisc::RequestExitWithStatus(false, 1, TEXT("DATour"));
		return;
	}
	TickerHandle = FTSTicker::GetCoreTicker().AddTicker(
		FTickerDelegate::CreateUObject(this, &UDATourSubsystem::Tick), 0.f);
}

void UDATourSubsystem::Deinitialize()
{
	if (TickerHandle.IsValid())
	{
		FTSTicker::GetCoreTicker().RemoveTicker(TickerHandle);
		TickerHandle.Reset();
	}
	Super::Deinitialize();
}

bool UDATourSubsystem::LoadShots(const FString& Path)
{
	FString Text;
	TSharedPtr<FJsonObject> Root;
	if (!FFileHelper::LoadFileToString(Text, *Path)
		|| !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Root) || !Root.IsValid())
	{
		return false;
	}
	Root->TryGetNumberField(TEXT("warmup"), WarmupFrames);
	const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
	if (!Root->TryGetArrayField(TEXT("shots"), List))
	{
		return false;
	}
	for (const TSharedPtr<FJsonValue>& Value : *List)
	{
		const TSharedPtr<FJsonObject>* Object = nullptr;
		if (!Value.IsValid() || !Value->TryGetObject(Object))
		{
			continue;
		}
		const FJsonObject& J = **Object;
		FDATourShot Shot;
		const TArray<TSharedPtr<FJsonValue>>* Pos = nullptr;
		if (!J.TryGetStringField(TEXT("name"), Shot.Name) || !J.TryGetArrayField(TEXT("pos"), Pos) || Pos->Num() != 3)
		{
			continue;
		}
		Shot.Location = FVector((*Pos)[0]->AsNumber(), (*Pos)[1]->AsNumber(), (*Pos)[2]->AsNumber());
		J.TryGetNumberField(TEXT("yaw"), Shot.Yaw);
		J.TryGetNumberField(TEXT("pitch"), Shot.Pitch);
		J.TryGetNumberField(TEXT("fov"), Shot.Fov);
		J.TryGetNumberField(TEXT("hour"), Shot.Hour);
		J.TryGetBoolField(TEXT("above_ground"), Shot.bAboveGround);
		J.TryGetNumberField(TEXT("settle"), Shot.SettleFrames);
		J.TryGetNumberField(TEXT("burst"), Shot.Burst);
		J.TryGetNumberField(TEXT("interval"), Shot.Interval);
		J.TryGetStringField(TEXT("gait"), Shot.Gait);
		J.TryGetNumberField(TEXT("move_yaw"), Shot.MoveYaw);
		J.TryGetNumberField(TEXT("follow"), Shot.FollowDistance);
		Shot.Burst = FMath::Max(Shot.Burst, 1);
		Shot.Interval = FMath::Max(Shot.Interval, 1);
		Shots.Add(Shot);
	}
	return Shots.Num() > 0;
}

float UDATourSubsystem::SurfaceZ(const FVector& Location) const
{
	const UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
	float Z = 0.f;
	FHitResult Hit;
	if (World && World->LineTraceSingleByChannel(Hit, FVector(Location.X, Location.Y, 60000.0),
		FVector(Location.X, Location.Y, -10000.0), ECC_Visibility))
	{
		Z = static_cast<float>(Hit.ImpactPoint.Z);
	}
	if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(World))
	{
		if (const ADAIslandManager* Manager = Sub->GetManager())
		{
			Z = FMath::Max(Z, Manager->QueryWater(FVector(Location.X, Location.Y, Z), false).StillZ);
		}
	}
	return Z;
}

void UDATourSubsystem::BeginShot(const FDATourShot& Shot)
{
	UWorld* World = GetGameInstance()->GetWorld();
	APlayerController* PC = World->GetFirstPlayerController();
	ADAStudentCharacter* Char = Cast<ADAStudentCharacter>(PC->GetPawn());

	if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(World))
	{
		if (ADAIslandManager* Manager = Sub->GetManager())
		{
			if (Shot.Hour >= 0.f)
			{
				Manager->SetHour(Shot.Hour);
			}
			Manager->bTimePaused = true;
		}
	}

	FVector Eye = Shot.Location;
	if (Shot.bAboveGround)
	{
		Eye.Z += SurfaceZ(Shot.Location);
	}
	if (Camera.IsValid())
	{
		Camera->SetActorLocationAndRotation(Eye, FRotator(Shot.Pitch, Shot.Yaw, 0.f));
		Camera->GetCameraComponent()->SetFieldOfView(Shot.Fov);
		PC->SetViewTarget(Camera.Get());
	}

	const bool bGait = !Shot.Gait.IsEmpty();
	Char->SetActorHiddenInGame(!bGait);
	Char->GetCharacterMovement()->StopMovementImmediately();
	if (bGait)
	{
		Char->SetActorLocationAndRotation(FVector(Shot.Location.X, Shot.Location.Y, SurfaceZ(Shot.Location) + 100.0),
			FRotator(0.f, Shot.MoveYaw, 0.f), false, nullptr, ETeleportType::TeleportPhysics);
		Char->GetCharacterMovement()->SetMovementMode(MOVE_Walking);
		PC->SetControlRotation(FRotator(0.f, Shot.MoveYaw, 0.f));
	}
	else
	{
		// Park the hidden student under the camera: level streaming, NPC animation and foot placement follow him.
		Char->GetCharacterMovement()->SetMovementMode(MOVE_None);
		Char->SetActorLocation(Eye, false, nullptr, ETeleportType::TeleportPhysics);
	}
}

void UDATourSubsystem::UpdateGait(const FDATourShot& Shot)
{
	APlayerController* PC = GetGameInstance()->GetWorld()->GetFirstPlayerController();
	ADAStudentCharacter* Char = Cast<ADAStudentCharacter>(PC->GetPawn());
	if (Shot.Gait == TEXT("view"))
	{
		// what the player sees: his own camera, looking along MoveYaw and Pitch
		PC->SetViewTarget(Char);
		PC->SetControlRotation(FRotator(Shot.Pitch, Shot.MoveYaw, 0.f));
		return;
	}
	if (Shot.Gait == TEXT("talk"))
	{
		// standing still and speaking, filmed at the height of the face
		if (UDAAvatarComponent* Avatar = Char->FindComponentByClass<UDAAvatarComponent>())
		{
			Avatar->SetTalking(true);
		}
		if (Camera.IsValid())
		{
			const FVector Eye = Char->GetActorLocation()
				+ FRotator(0.f, Shot.Yaw, 0.f).Vector() * -Shot.FollowDistance + FVector(0.0, 0.0, 66.0);
			Camera->SetActorLocationAndRotation(Eye, FRotator(Shot.Pitch, Shot.Yaw, 0.f));
		}
		return;
	}
	Char->SetTourGait(Shot.Gait);
	Char->AddMovementInput(FRotator(0.f, Shot.MoveYaw, 0.f).Vector(), 1.f);
	if (Camera.IsValid())
	{
		const FVector Eye = Char->GetActorLocation()
			+ FRotator(0.f, Shot.Yaw, 0.f).Vector() * -Shot.FollowDistance + FVector(0.0, 0.0, 15.0);
		Camera->SetActorLocationAndRotation(Eye, FRotator(Shot.Pitch, Shot.Yaw, 0.f));
	}
}

bool UDATourSubsystem::Tick(float DeltaSeconds)
{
	(void)DeltaSeconds;
	UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
	APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
	ADAHUD* HUD = PC ? Cast<ADAHUD>(PC->GetHUD()) : nullptr;
	ADAStudentCharacter* Char = PC ? Cast<ADAStudentCharacter>(PC->GetPawn()) : nullptr;
	if (!HUD || !Char || !World->HasBegunPlay())
	{
		return true;
	}

	++Frame;
	if (ShotIndex < 0)
	{
		if (Frame == 1)
		{
			HUD->CloseTitle();
			HUD->bShowHUD = false;
			FActorSpawnParameters Params;
			Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
			Camera = World->SpawnActor<ACameraActor>(FVector::ZeroVector, FRotator::ZeroRotator, Params);
			if (Camera.IsValid())
			{
				Camera->GetCameraComponent()->bConstrainAspectRatio = false;
			}
			BeginShot(Shots[0]);
		}
		if (Frame < WarmupFrames)
		{
			return true;
		}
		ShotIndex = 0;
		Frame = 0;
		BeginShot(Shots[0]);
		return true;
	}

	if (ShotIndex >= Shots.Num())
	{
		// A few frames for the last picture to reach the disk.
		if (Frame > 20)
		{
			UE_LOG(LogDATour, Display, TEXT("DATour: PASS %d shots, %d pictures in %s"), Shots.Num(), Requested, *OutDir);
			FPlatformMisc::RequestExitWithStatus(false, 0, TEXT("DATour"));
			return false;
		}
		return true;
	}

	const FDATourShot& Shot = Shots[ShotIndex];
	if (!Shot.Gait.IsEmpty())
	{
		UpdateGait(Shot);
	}
	const int32 Since = Frame - Shot.SettleFrames;
	// What a frame of this view costs in real time: the second half of the settling, before a picture stalls it.
	const double Now = FPlatformTime::Seconds();
	if (Since < 0 && Frame > Shot.SettleFrames / 2)
	{
		FrameTimes.Add((Now - LastFrameTime) * 1000.0);
	}
	LastFrameTime = Now;
	if (Since == 0)
	{
		if (FrameTimes.Num() > 0)
		{
			FrameTimes.Sort();
			UE_LOG(LogDATour, Display, TEXT("DATour: %s frame %.1f ms (median), %.1f ms (95th percentile) of %d frames"), *Shot.Name,
				FrameTimes[(FrameTimes.Num() - 1) / 2], FrameTimes[FMath::Min(FrameTimes.Num() * 95 / 100, FrameTimes.Num() - 1)],
				FrameTimes.Num());
			FrameTimes.Reset();
		}
		GaitStart = World->GetTimeSeconds();
		GaitStartLocation = Char->GetActorLocation();
	}
	if (Since >= 0 && Since % Shot.Interval == 0 && Since / Shot.Interval < Shot.Burst)
	{
		const FString File = Shot.Burst > 1
			? FString::Printf(TEXT("%s_%02d.png"), *Shot.Name, Since / Shot.Interval)
			: Shot.Name + TEXT(".png");
		FScreenshotRequest::RequestScreenshot(FPaths::Combine(OutDir, File), false, false);
		++Requested;
	}
	if (Since >= Shot.Burst * Shot.Interval + 2)
	{
		if (!Shot.Gait.IsEmpty())
		{
			const double Seconds = FMath::Max(World->GetTimeSeconds() - GaitStart, 1.0e-3);
			UE_LOG(LogDATour, Display, TEXT("DATour: %s %s %.2f m/s over %.1f m, rising %.1f m, water %.0f cm deep"), *Shot.Name, *Shot.Gait,
				FVector::Dist2D(Char->GetActorLocation(), GaitStartLocation) / Seconds / 100.0,
				FVector::Dist2D(Char->GetActorLocation(), GaitStartLocation) / 100.0,
				(Char->GetActorLocation().Z - GaitStartLocation.Z) / 100.0, Char->GetWadeDepth());
			if (Shot.Gait == TEXT("view") && PC->PlayerCameraManager)
			{
				const FVector Eye = PC->PlayerCameraManager->GetCameraLocation();
				UE_LOG(LogDATour, Display, TEXT("DATour: %s player at Z %.0f, camera at Z %.0f, %.0f cm above ground or water"), *Shot.Name,
					Char->GetActorLocation().Z, Eye.Z, Eye.Z - SurfaceZ(Eye));
			}
			Char->SetTourGait(FString());
			if (UDAAvatarComponent* Avatar = Shot.Gait == TEXT("talk") ? Char->FindComponentByClass<UDAAvatarComponent>() : nullptr)
			{
				Avatar->SetTalking(false);
			}
		}
		++ShotIndex;
		Frame = 0;
		if (ShotIndex < Shots.Num())
		{
			BeginShot(Shots[ShotIndex]);
		}
	}
	return true;
}
