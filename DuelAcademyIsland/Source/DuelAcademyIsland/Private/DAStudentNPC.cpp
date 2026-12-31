// Duel Academy Island - ambient student NPC.

#include "DAStudentNPC.h"

#include "AIController.h"
#include "Components/CapsuleComponent.h"
#include "DAAvatarComponent.h"
#include "DACardDatabase.h"
#include "DAHUD.h"
#include "DAIslandSubsystem.h"
#include "DALivingMotion.h"
#include "DAStorySubsystem.h"
#include "DAStudentCharacter.h"
#include "DAViewDistance.h"
#include "Engine/World.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "GameFramework/PlayerController.h"


namespace
{
	ADAHUD* GetDuelHUD(const AActor* Context)
	{
		if (const UWorld* World = Context ? Context->GetWorld() : nullptr)
		{
			if (APlayerController* PC = World->GetFirstPlayerController())
			{
				return Cast<ADAHUD>(PC->GetHUD());
			}
		}
		return nullptr;
	}

	/** Degrees off the way to go that are turned on the spot, and how few are left when the walk begins. */
	constexpr float TurnOnTheSpot = 40.f;
	constexpr float TurnedEnough = 12.f;

	/** What a student gets at a distance: up to From cm, one update every Interval seconds, a shadow and the cel outline. */
	struct FDetail
	{
		double UpTo;
		float Interval;
		bool bShadow;
	};
	constexpr FDetail Details[] = {
		{ 3000.0, 0.f, true },            // in talking range and around: every frame
		{ 7000.0, 1.f / 30.f, true },
		{ 12000.0, 1.f / 15.f, true },
		{ 1.0e12, 1.f / 5.f, false } };    // thirty pixels tall on a 4K screen, or not there at all
	/** Farther away a student is under twenty pixels tall on a 4K screen, and is not drawn. */
	constexpr float DrawDistance = 22000.f;

	FString DuelistIdFromName(const FString& Name)
	{
		if (Name.Contains(TEXT("Sheppard"), ESearchCase::IgnoreCase)) return TEXT("sheppard");
		if (Name.Contains(TEXT("Crowler"), ESearchCase::IgnoreCase)) return TEXT("crowler");
		if (Name.Contains(TEXT("Fontaine"), ESearchCase::IgnoreCase)) return TEXT("fontaine");
		if (Name.Contains(TEXT("Shadow Duelist"), ESearchCase::IgnoreCase)) return TEXT("shadow_duelist");
		if (Name.Contains(TEXT("Goblin King"), ESearchCase::IgnoreCase)) return TEXT("topher");
		FString First = Name;
		int32 Space = INDEX_NONE;
		if (Name.FindChar(TEXT(' '), Space))
		{
			First = Name.Left(Space);
		}
		return First.ToLower();
	}
}

ADAStudentNPC::ADAStudentNPC()
{
	PrimaryActorTick.bCanEverTick = true;
	GetCapsuleComponent()->InitCapsuleSize(36.f, 92.f);

	bUseControllerRotationYaw = false;
	UCharacterMovementComponent* Move = GetCharacterMovement();
	Move->bOrientRotationToMovement = true;
	// Human pacing: about a third of a second to reach a stroll from standing (a step or two),
	// the same to stop, and turns at a walking person's rate instead of snapping round.
	Move->RotationRate = FRotator(0.f, 200.f, 0.f);
	Move->MaxWalkSpeed = StrollSpeed;
	Move->MaxAcceleration = 450.f;
	Move->BrakingDecelerationWalking = 450.f;
	Move->bUseSeparateBrakingFriction = true;     // (the ground friction would halve that third of a second again)
	Move->BrakingFriction = 0.f;
	Move->GroundFriction = 6.f;
	Move->SetWalkableFloorAngle(40.f);

	AIControllerClass = AAIController::StaticClass();
	AutoPossessAI = EAutoPossessAI::PlacedInWorldOrSpawned;

	Avatar = CreateDefaultSubobject<UDAAvatarComponent>(TEXT("Avatar"));
	Avatar->SetupAttachment(GetCapsuleComponent());
	Avatar->SetRelativeLocation(FVector(0.0, 0.0, -92.0));
	Avatar->bCrowd = true;
	Avatar->MaxDrawDistance = DrawDistance;

	GetMesh()->SetVisibility(false);
	GetMesh()->SetCollisionEnabled(ECollisionEnabled::NoCollision);
}

void ADAStudentNPC::BeginPlay()
{
	Rng.Initialize(static_cast<int32>(GetUniqueID() * 7919u + 17u));
	// WanderRadius drives a centre + random offset; a negative or NaN radius
	// moves the NPC to invalid targets (NaN never compares below the stop
	// distance, so it would keep pushing forever).
	WanderRadius = FMath::IsFinite(WanderRadius) ? FMath::Max(WanderRadius, 0.f) : 0.f;
	StrollSpeed = FMath::IsFinite(StrollSpeed) ? FMath::Max(StrollSpeed, 1.f) : 140.f;
	if (Avatar)
	{
		Avatar->Dorm = Dorm;
		Avatar->BodyScale = BodyScale > 0.f ? BodyScale : Rng.FRandRange(0.93f, 1.05f);
		if (!CastMesh.IsEmpty())
		{
			Avatar->CastMesh = CastMesh;
			Avatar->AnimGroup = AnimGroup;
		}
		Avatar->bDormTint = bDormTint;
		static const FLinearColor Hair[] = {
			FLinearColor(0.05f, 0.025f, 0.01f), FLinearColor(0.20f, 0.07f, 0.02f), FLinearColor(0.01f, 0.01f, 0.012f),
			FLinearColor(0.55f, 0.35f, 0.08f), FLinearColor(0.02f, 0.05f, 0.25f), FLinearColor(0.45f, 0.05f, 0.03f) };
		Avatar->HairColor = bOverrideHairColor
			? HairColor
			: Hair[Rng.RandRange(0, static_cast<int32>(UE_ARRAY_COUNT(Hair)) - 1)];
		Avatar->bShowDuelDisk = Rng.FRand() < 0.6f;
		// The generic students share one body and one idle per group: each stands like one of the named characters built
		// on the same skeleton, the same one every time.
		if (bDormTint && Avatar->CastMesh.Contains(TEXT("Student")))
		{
			static const TMap<FString, TArray<FString>> Stances = {
				{ TEXT("VroidC"), TArray<FString>{ TEXT("StudentM1"), TEXT("Jaden"), TEXT("Zane"), TEXT("Bastion"), TEXT("Syrus"), TEXT("Chumley"), TEXT("Hero") } },
				{ TEXT("VroidA"), TArray<FString>{ TEXT("StudentF1"), TEXT("Alexis"), TEXT("Jasmine"), TEXT("Heroine") } },
				{ TEXT("VroidB"), TArray<FString>{ TEXT("StudentF2"), TEXT("Mindy") } } };
			if (const TArray<FString>* Known = Stances.Find(Avatar->AnimGroup))
			{
				Avatar->IdleOverride = (*Known)[PersonalSeed() % static_cast<uint32>(Known->Num())];
			}
		}
	}
	Super::BeginPlay();

	if (!DisplayName.IsEmpty())
	{
		const FString Id = DuelistIdFromName(DisplayName);
		static const TMap<FString, FString> DuelistDecks = {
			{ TEXT("jaden"), TEXT("jaden_year1") },
			{ TEXT("syrus"), TEXT("syrus_roids") },
			{ TEXT("chumley"), TEXT("chumley_koala") },
			{ TEXT("bastion"), TEXT("bastion_chem") },
			{ TEXT("chazz"), TEXT("chazz_ojama") },
			{ TEXT("alexis"), TEXT("alexis_cyber") },
			{ TEXT("jasmine"), TEXT("jasmine_amazoness") },
			{ TEXT("mindy"), TEXT("mindy_fairy") },
			{ TEXT("zane"), TEXT("zane_cyber") },
			{ TEXT("crowler"), TEXT("crowler_ancient_gear") },
			{ TEXT("banner"), TEXT("banner_alchemy") },
			{ TEXT("sheppard"), TEXT("sheppard_year1") },
			{ TEXT("brier"), TEXT("brier_quiz") },
			{ TEXT("beauregard"), TEXT("beauregard_rock") },
			{ TEXT("sartyr"), TEXT("sartyr_curry") },
			{ TEXT("fontaine"), TEXT("fontaine_nurse") },
			{ TEXT("topher"), TEXT("topher_goblin") },
			{ TEXT("conklin"), TEXT("conklin_dino") },
			{ TEXT("damon"), TEXT("damon_exodia") },
			{ TEXT("dimitri"), TEXT("dimitri_copycat") },
			{ TEXT("gerard"), TEXT("gerard_quiz") },
			{ TEXT("blair"), TEXT("blair_toon") },
			{ TEXT("torrey"), TEXT("torrey_insect") },
			{ TEXT("shadow_duelist"), TEXT("shadow_duelist_fiend") },
			{ TEXT("titan"), TEXT("shadow_duelist_fiend") },
			{ TEXT("mimicry"), TEXT("mimicry_stall") },
			{ TEXT("pharaoh"), TEXT("pharaoh_guardian") }
		};
		if (const FString* Deck = DuelistDecks.Find(Id))
		{
			bDuelist = true;
			DuelOpponentId = Id.StartsWith(TEXT("dr.")) ? TEXT("crowler") : Id;
			DuelDeckId = *Deck;
		}
	}

	Home = GetActorLocation();
	Target = Home;
	DetailTimer = Rng.FRandRange(0.f, 0.25f);   // (not all of them in the same frame)
	IdleTime = Rng.FRandRange(0.5f, 4.f);
	LineIndex = Rng.RandRange(0, 100);
	// Nobody walks at quite the same pace; short legs are slower, and nobody strolls faster than the walk take is
	// authored (150 cm/s at full size), so the pose stays a pure walk.
	const float Size = Avatar ? Avatar->BodyScale : 1.f;
	const float Personal = 0.86f + 0.20f * static_cast<float>((PersonalSeed() >> 8) % 1000u) / 999.f;
	GetCharacterMovement()->MaxWalkSpeed = FMath::Min(StrollSpeed * Personal, 150.f) * Size;
	if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(this))
	{
		Sub->RegisterInteractable(this);
	}
}

uint32 ADAStudentNPC::PersonalSeed() const
{
	// from what the build gave this student, not from the object id: the same person on every visit
	const FVector At = GetActorLocation();
	return HashCombine(GetTypeHash(DisplayName), GetTypeHash(FIntVector(FMath::RoundToInt32(At.X / 10.0), FMath::RoundToInt32(At.Y / 10.0), 0)));
}

void ADAStudentNPC::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(this))
	{
		Sub->UnregisterInteractable(this);
	}
	Super::EndPlay(EndPlayReason);
}

FString ADAStudentNPC::GetInteractName() const
{
	return DisplayName.IsEmpty() ? DuelAcademy::DormName(Dorm) + TEXT(" student") : DisplayName;
}

void ADAStudentNPC::SetWanderHome(const FVector& NewHome)
{
	if (WanderPoints.Num() > 0 && FVector::Dist2D(NewHome, Home) > 100.0)
	{
		// the precomputed strolls were checked round the old home only: stand at the new one instead
		WanderPoints.Reset();
	}
	Home = NewHome;
	Target = NewHome;
	ProbeTimer = 0.f;
	SetWalking(true);
	IdleTime = Rng.FRandRange(0.5f, 2.f);
	StuckTime = 0.f;
	if (UCharacterMovementComponent* Move = GetCharacterMovement())
	{
		Move->StopMovementImmediately();
	}
}

bool ADAStudentNPC::CanInteract(const ADAStudentCharacter* By) const
{
	const ADAHUD* HUD = GetDuelHUD(this);
	return !HUD || !HUD->IsDuelOpen();
}

void ADAStudentNPC::Interact(ADAStudentCharacter* By)
{
	// Talk-triggered story events are deliberately skipped by the auto-start
	// path; this is the world interaction that starts them. A named NPC can be
	// both a story contact and a free duelist, so the story gets first refusal.
	if (UDAStorySubsystem* Story = UDAStorySubsystem::Get(this))
	{
		const FString StoryNpcId = !DuelOpponentId.IsEmpty() ? DuelOpponentId : DisplayName;
		if (Story->NotifyTalkToNPC(StoryNpcId))
		{
			TalkTime = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.f;
			bHasTalked = true;
			return;
		}
	}

	if (bDuelist && bHasTalked)
	{
		if (ADAHUD* HUD = GetDuelHUD(this))
		{
			HUD->OpenDuelDeckSelect(DuelOpponentId, GetInteractName(), DuelDeckId);
			if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(this))
			{
				Sub->PlayUISound(TEXT("A_DuelStart"), 1.f);
			}
			return;
		}
	}

	const TArray<FString>& Said = Lines.Num() > 0 ? Lines : DuelAcademy::NpcLines(Dorm);
	if (Said.Num() == 0)
	{
		return;
	}
	TalkTime = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.f;
	bHasTalked = true;
	FString Line = Said[LineIndex % Said.Num()];
	++LineIndex;
	bool bSnub = false;
	// Generic students (roster identities included) still react to the player's
	// dorm; named characters keep their own lines.
	if (bDormTint && By && By->GetDorm() != Dorm && Dorm == EDADorm::Obelisk && By->GetDorm() == EDADorm::Slifer && Rng.FRand() < 0.5f)
	{
		Line = TEXT("A Slifer Slacker talking to an Obelisk? How bold. ...Fine, what do you want?");
		bSnub = true;
	}
	// about 14 characters a second, the pace the message is read at
	SpeakSeconds = FMath::Clamp(Line.Len() / 14.f, 1.6f, 5.6f);
	if (Avatar)
	{
		// Body language while talking: a dismissive head shake for the snub, a nod otherwise.
		Avatar->PlayGesture(bSnub ? TEXT("No") : TEXT("Yes"));
		GreetTime = GetWorld() ? GetWorld()->GetTimeSeconds() : GreetTime;
	}
	if (UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(this))
	{
		FDAMessage Msg;
		Msg.Title = GetInteractName();
		Msg.Body = FString::Printf(TEXT("\"%s\""), *Line);
		Msg.Accent = DuelAcademy::DormColor(Dorm) * 1.6f;
		Msg.Accent.A = 1.f;
		Msg.Duration = 7.f;
		Sub->PushMessage(Msg);
		Sub->PlayUISound(TEXT("A_UIClick"), 0.4f);
	}
}

bool ADAStudentNPC::WalkTowards(const FVector& Dir, float DeltaSeconds)
{
	// Setting off: turn on the spot first, stepping round, and then walk the way the body faces. (Walking at once, a
	// student turned away from the spot would travel most of a metre sideways and backwards.)
	const float Heading = static_cast<float>(Dir.Rotation().Yaw);
	const float Off = FMath::Abs(FMath::FindDeltaAngleDegrees(static_cast<float>(GetActorRotation().Yaw), Heading));
	if (Off > (bTurning ? TurnedEnough : TurnOnTheSpot))
	{
		bTurning = true;
		// (eased at the end, like the turn towards the player)
		const FRotator Eased = FMath::RInterpTo(GetActorRotation(), FRotator(0.f, Heading, 0.f), DeltaSeconds, 5.f);
		SetActorRotation(FMath::RInterpConstantTo(GetActorRotation(), Eased, DeltaSeconds, 150.f));
		return false;
	}
	bTurning = false;
	SetWalking(true);
	const FFindFloorResult& Floor = GetCharacterMovement()->CurrentFloor;
	const float Hill = Floor.bBlockingHit ? DALiving::SlopePace(DALiving::GradeAlong(Floor.HitResult.ImpactNormal, Dir)) : 1.f;
	AddMovementInput(Dir, FMath::Max(0.3f, FMath::Cos(FMath::DegreesToRadians(Off)) * Hill));
	return true;
}

void ADAStudentNPC::PickNewTarget()
{
	IdleTime = 0.f;
	StuckTime = 0.f;
	ProbeTimer = 0.f;
	bTurning = false;
	if (bWanderPointsOnly || WanderPoints.Num() > 0)
	{
		// precomputed clear routes: out to one spot, then back home before the next
		const bool bAtHome = FVector::Dist2D(GetActorLocation(), Home) < 80.0;
		if (!bAtHome || WanderPoints.Num() == 0)
		{
			Target = Home;
		}
		else
		{
			Target = WanderPoints[Rng.RandRange(0, WanderPoints.Num() - 1)];
		}
		return;
	}
	// random strolls round home (spawn points without a precomputed route): try a few spots and take the
	// first one the capsule can reach in a straight line; with none clear, stand a while and try again
	for (int32 Try = 0; Try < 8; ++Try)
	{
		const float Angle = Rng.FRandRange(0.f, 2.f * PI);
		const float Dist = Rng.FRandRange(0.25f, 1.f) * WanderRadius;
		const FVector Candidate = Home + FVector(FMath::Cos(Angle) * Dist, FMath::Sin(Angle) * Dist, 0.0);
		if (IsClearWalk(Candidate))
		{
			Target = Candidate;
			return;
		}
	}
	Target = GetActorLocation();
	IdleTime = Rng.FRandRange(2.f, 5.f);
}

bool ADAStudentNPC::IsClearWalk(const FVector& To) const
{
	const UWorld* World = GetWorld();
	const UCapsuleComponent* Capsule = GetCapsuleComponent();
	if (!World || !Capsule)
	{
		return false;
	}
	// The swept capsule starts a hand above the feet (Lift twice over: the centre goes up and the half
	// height shrinks), so the floor and low thresholds the NPC steps over do not count as obstacles.
	const float Lift = 15.f;
	const float Radius = Capsule->GetScaledCapsuleRadius();
	const float HalfHeight = FMath::Max(Capsule->GetScaledCapsuleHalfHeight() - Lift, Radius + 1.f);
	FVector Start = GetActorLocation();
	FVector End(To.X, To.Y, Start.Z);
	Start.Z += Lift;
	End.Z += Lift;
	FCollisionQueryParams Params(SCENE_QUERY_STAT(DANpcWanderSweep), false, this);
	FCollisionObjectQueryParams Objects;
	Objects.AddObjectTypesToQuery(ECC_WorldStatic);
	Objects.AddObjectTypesToQuery(ECC_WorldDynamic);
	return !World->SweepTestByObjectType(Start, End, FQuat::Identity, Objects,
		FCollisionShape::MakeCapsule(Radius, HalfHeight), Params);
}

bool ADAStudentNPC::IsSafeAhead(const FVector& Dir) const
{
	const UWorld* World = GetWorld();
	if (!World)
	{
		return false;
	}
	// Refuse to walk off ledges / into water: probe the ground 1.2 m ahead.
	const FVector Start = GetActorLocation() + Dir * 120.0;
	FHitResult Hit;
	FCollisionQueryParams Params(SCENE_QUERY_STAT(DANpcLedge), false, this);
	const bool bHit = World->LineTraceSingleByChannel(Hit, Start, Start - FVector(0.0, 0.0, 260.0), ECC_Visibility, Params);
	if (!bHit)
	{
		return false;
	}
	if (const UDAIslandSubsystem* Sub = UDAIslandSubsystem::Get(this))
	{
		if (Hit.ImpactPoint.Z < Sub->GetWaterSurfaceZ(Hit.ImpactPoint) + 20.f)
		{
			return false;
		}
	}
	return true;
}

void ADAStudentNPC::SetWalking(bool bOn)
{
	UCharacterMovementComponent* Move = GetCharacterMovement();
	if (Move->IsComponentTickEnabled() != bOn)
	{
		Move->SetComponentTickEnabled(bOn);
	}
	RestLocation = GetActorLocation();
	AwakeTicks = 0;
}

void ADAStudentNPC::RestFeet()
{
	// Somebody who stands still on firm ground needs no character movement: it would look for the same floor, with a
	// capsule sweep, every frame for each of two hundred students.
	const UCharacterMovementComponent* Move = GetCharacterMovement();
	if (!Move->IsComponentTickEnabled())
	{
		if (!GetActorLocation().Equals(RestLocation, 1.0))
		{
			SetWalking(true);   // carried off by the schedule or the story: find the floor there
		}
		return;
	}
	// (the movement gets a few updates of its own first: until then its floor may be the one of before)
	if (++AwakeTicks < 4 || Move->MovementMode != MOVE_Walking || !Move->CurrentFloor.bBlockingHit || GetVelocity().SizeSquared() > 1.0)
	{
		return;
	}
	const UPrimitiveComponent* Ground = Move->CurrentFloor.HitResult.GetComponent();
	if (!Ground || Ground->Mobility != EComponentMobility::Movable)   // (a deck in the waves moves on under the feet)
	{
		SetWalking(false);
	}
}

void ADAStudentNPC::UpdateDetail(float DeltaSeconds)
{
	DetailTimer -= DeltaSeconds;
	if (DetailTimer > 0.f)
	{
		return;
	}
	DetailTimer = 0.25f;
	const double Away = DAView::Distance(GetWorld(), GetActorLocation());
	int32 Wanted = 0;
	// (a tenth farther before it is let go again, so that nobody flickers between two)
	while (Away > Details[Wanted].UpTo * (Wanted >= Detail ? 1.1 : 1.0))
	{
		++Wanted;
	}
	if (Wanted == Detail)
	{
		return;
	}
	Detail = Wanted;
	const FDetail& Now = Details[Detail];
	DAView::SetInterval(PrimaryActorTick, Now.Interval);
	DAView::SetInterval(GetCharacterMovement()->PrimaryComponentTick, Now.Interval);
	if (Avatar)
	{
		DAView::SetInterval(Avatar->PrimaryComponentTick, Now.Interval);
		Avatar->SetFineDetail(Now.bShadow);
	}
}

void ADAStudentNPC::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	UpdateDetail(DeltaSeconds);
	const UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}

	// Face the player while talking / when they come close.
	const APlayerController* PC = World->GetFirstPlayerController();
	const APawn* Player = PC ? PC->GetPawn() : nullptr;
	const bool bTalking = World->GetTimeSeconds() - TalkTime < 6.f;
	const bool bNear = Player && FVector::Dist(Player->GetActorLocation(), GetActorLocation()) < 260.f;
	const bool bAttend = Player && (bTalking || bNear);
	if (!bAttend && (IdleTime > 0.f || WanderRadius <= 1.f || (bWanderPointsOnly && WanderPoints.Num() == 0)))
	{
		RestFeet();
	}
	if (Avatar && (bAttend || bTalking || bAttended))   // (and once more to look away again)
	{
		// anime cast: speak for the first seconds of a conversation, look the player in the eye while
		// talking or standing close, smile while chatting
		const bool bSpeaking = bHasTalked && World->GetTimeSeconds() - TalkTime < SpeakSeconds;
		Avatar->SetTalking(bSpeaking);
		static const FName Joy(TEXT("Joy"));
		Avatar->SetEmotion(Joy, bTalking ? 0.25f : 0.f);
		if (Player)
		{
			Avatar->SetLookAt(Player->GetPawnViewLocation(), bTalking || bNear);
		}
		else
		{
			Avatar->SetLookAt(FVector::ZeroVector, false);
		}
	}
	bAttended = bAttend || bTalking;
	if (Player && (bTalking || bNear))
	{
		const FVector To = Player->GetActorLocation() - GetActorLocation();
		const FRotator Want(0.f, FMath::RadiansToDegrees(FMath::Atan2(To.Y, To.X)), 0.f);
		// Turn towards the player at a natural rate (eased at the end) rather than spinning on
		// the spot: at most ~150 deg/s.
		const FRotator Eased = FMath::RInterpTo(GetActorRotation(), Want, DeltaSeconds, 5.f);
		SetActorRotation(FMath::RInterpConstantTo(GetActorRotation(), Eased, DeltaSeconds, 150.f));
		// Greet once the student has (almost) turned to face the player, at most every 45 s.
		const float Now = World->GetTimeSeconds();
		const float Facing = FMath::Abs(FMath::FindDeltaAngleDegrees(GetActorRotation().Yaw, Want.Yaw));
		if (!bTalking && Avatar && Facing < 25.f && Now - GreetTime > 45.f && GetVelocity().Size2D() < 20.f)
		{
			if (Avatar->PlayGesture(TEXT("Wave")))
			{
				GreetTime = Now;
			}
		}
		return;
	}

	if (WanderRadius <= 1.f || (bWanderPointsOnly && WanderPoints.Num() == 0))
	{
		return;
	}

	if (IdleTime > 0.f)
	{
		IdleTime -= DeltaSeconds;
		if (IdleTime <= 0.f)
		{
			PickNewTarget();
		}
		return;
	}

	FVector To = Target - GetActorLocation();
	To.Z = 0.0;
	if (To.Size() < 60.0)
	{
		IdleTime = Rng.FRandRange(2.f, 7.f);
		return;
	}
	const FVector Dir = To.GetSafeNormal();
	// The probe looks 1.2 m ahead, a second's walk: a few looks a second see every ledge in time.
	ProbeTimer -= DeltaSeconds;
	if (ProbeTimer <= 0.f)
	{
		ProbeTimer = 0.2f;
		if (!IsSafeAhead(Dir))
		{
			ProbeTimer = 0.f;
			IdleTime = Rng.FRandRange(0.5f, 2.f);
			return;
		}
	}
	if (!WalkTowards(Dir, DeltaSeconds))
	{
		StuckTime = 0.f;
		return;
	}

	// Got stuck against something? Pick another spot.
	if (GetVelocity().Size2D() < 20.f)
	{
		StuckTime += DeltaSeconds;
		if (StuckTime > 1.5f)
		{
			IdleTime = Rng.FRandRange(0.5f, 2.f);
			if (WanderPoints.Num() > 0)
			{
				Target = Home;      // something (the player) blocks the route: head home after the pause
			}
		}
	}
	else
	{
		StuckTime = 0.f;
	}
}
