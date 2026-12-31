// The parts of WorldShim.h that do something: the tick, the queries against the island, the capsule walk, the camera arm.
#include "WorldShim.h"
#include "WorldShimKernel.h"
#include <sstream>

FShimKernel GKernel;

UObject::UObject() { static uint32 Next = 0; ShimId = ++Next; ShimClass = nullptr; }
UClass* UObject::StaticClass() { static UClass* C = ShimClassOf<UObject>("UObject", nullptr); return C; }

std::string ShimQuote(const std::string& S)
{
	std::string Out = "\"";
	for (char C : S)
	{
		if (C == '"' || C == '\\') { Out += '\\'; Out += C; }
		else if ((unsigned char)C < 32) { char B[8]; std::snprintf(B, sizeof(B), "\\u%04x", C); Out += B; }
		else Out += C;
	}
	return Out + "\"";
}
std::string ShimNumbers(std::initializer_list<double> V)
{
	std::string S = "[";
	for (double X : V) { char B[40]; std::snprintf(B, sizeof(B), "%.10g", X); S += (S.size() > 1 ? "," : "") + std::string(std::isfinite(X) ? B : "null"); }
	return S + "]";
}

/** One object per path, made when it is first asked for. */
UObject* ShimAsset(const std::string& Path, UClass* Class)
{
	static std::map<std::string, UObject*> Known;
	ShimAsked().insert(Path);
	UObject*& O = Known[Path];
	if (!O)
	{
		if (Class == UMaterialInterface::StaticClass()) Class = UMaterial::StaticClass();
		const size_t Dot = Path.find_last_of("./");
		O = ShimMake<UObject>(nullptr, FString(Dot == std::string::npos ? Path : Path.substr(Dot + 1)), Class);
		if (UStaticMesh* M = Cast<UStaticMesh>(O)) if (auto It = GKernel.Meshes.find(*O->GetName()); It != GKernel.Meshes.end()) M->Box = It->second;
		if (USoundBase* S = Cast<USoundBase>(O)) if (auto It = GKernel.Sounds.find(*O->GetName()); It != GKernel.Sounds.end()) S->Duration = It->second;
	}
	return O;
}

bool UGameplayStatics::SaveGameToMemory(USaveGame* S, TArray<uint8>& Out)
{
	std::string All = *S->GetClass()->GetName();
	for (const UClass* C = S->GetClass(); C; C = C->Super) for (const auto& [Name, P] : C->Properties) if (const std::string V = P.Get(S); V != "null") All += "\n" + Name + "\n" + V;
	Out.Reset();
	for (char C : All) Out.Add((uint8)C);
	return true;
}
USaveGame* UGameplayStatics::LoadGameFromMemory(const TArray<uint8>& In)
{
	std::istringstream S(std::string((const char*)In.GetData(), In.Num()));
	std::string Name, V;
	std::getline(S, Name);
	auto It = UClass::All().find(Name);
	USaveGame* O = It == UClass::All().end() ? nullptr : Cast<USaveGame>(ShimMake<UObject>(nullptr, FString(), It->second));
	while (O && std::getline(S, Name) && std::getline(S, V))
	{
		TArray<TSharedPtr<FJsonValue>> J;
		const FShimProperty* P = O->GetClass()->Find(Name);
		if (!P || !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(FString("[" + V + "]")), J) || J.Num() != 1 || !P->Set(O, *J[0])) return nullptr;
	}
	return O;
}

static int Base64Of(char C) { return C >= 'A' && C <= 'Z' ? C - 'A' : C >= 'a' && C <= 'z' ? C - 'a' + 26 : C >= '0' && C <= '9' ? C - '0' + 52 : C == '+' ? 62 : C == '/' ? 63 : -1; }
bool FBase64::Decode(const FString& In, TArray<uint8>& Out)
{
	Out.Reset();
	uint32 Bits = 0;
	int N = 0;
	for (const TCHAR* P = *In; *P && *P != '='; ++P)
	{
		const int V = Base64Of(*P);
		if (V < 0) return false;
		Bits = Bits << 6 | V;
		if ((N += 6) >= 8) { N -= 8; Out.Add((uint8)(Bits >> N)); }
	}
	return true;
}
FString FBase64::Encode(const TArray<uint8>&) { ShimFatal("FBase64::Encode", __FILE__, __LINE__); }

void FTSTicker::Tick(float Delta)
{
	for (const FEntry& E : std::vector<FEntry>(Entries))
	{
		auto Find = [&]() { return std::find_if(Entries.begin(), Entries.end(), [&](const FEntry& X) { return X.Id == E.Id; }); };
		auto It = Find();
		if (It == Entries.end() || (It->Left -= Delta) > 0.f) continue;
		It->Left = It->Delay;
		const bool bAgain = E.D.IsBound() && E.D.Execute(Delta);
		if (!bAgain && (It = Find()) != Entries.end()) Entries.erase(It);
	}
}
void FTimerManager::Tick(float Delta)
{
	Now += Delta;
	for (const FTimer& T : std::vector<FTimer>(Timers))
	{
		if (T.At > Now) continue;
		auto It = std::find_if(Timers.begin(), Timers.end(), [&](const FTimer& X) { return X.Id == T.Id; });
		if (It == Timers.end()) continue;
		if (T.bLoop) It->At = Now + T.Rate; else Timers.erase(It);
		T.D.ExecuteIfBound();
	}
}

// ---- actors -------------------------------------------------------------------------------------------------------------
void UActorComponent::RegisterComponent()
{
	bShimRegistered = true;
	OnRegister();
	if (ShimOwner && ShimOwner->bBegun && !bShimBegun) { bShimBegun = true; BeginPlay(); }
}
void AActor::BeginPlay()
{
	bBegun = true;
	for (size_t I = 0; I < Components.size(); ++I) if (UActorComponent* C = Components[I]; !C->bShimBegun) { C->bShimBegun = true; C->BeginPlay(); }
}
void AActor::ShimBegin()
{
	if (bBegun || bShimGone) return;
	ShimBirth = GWorld->GetTimeSeconds();
	BeginPlay();
	bBegun = true;
	for (UActorComponent* C : Components)
		if (UPrimitiveComponent* P = Cast<UPrimitiveComponent>(C); P && P->bGenerateOverlaps && Cast<UShapeComponent>(P) && !Cast<APawn>(this)) GWorld->Triggers.push_back(P);
	if (APawn* P = Cast<APawn>(this)) GWorld->UpdateOverlaps(P);
}
void AActor::FinishSpawning(const FTransform& T, bool)
{
	if (bConstructed) return;
	bConstructed = true;
	SetActorTransform(T);
	OnConstruction(T);
	for (UActorComponent* C : std::vector<UActorComponent*>(Components)) { C->bShimRegistered = true; C->OnRegister(); }
	PostInitializeComponents();
	if (APawn* P = Cast<APawn>(this))
		if (!P->Controller && P->AIControllerClass && (P->AutoPossessAI == EAutoPossessAI::PlacedInWorldOrSpawned || P->AutoPossessAI == EAutoPossessAI::Spawned))
			if (AController* C = GWorld->SpawnActor<AController>(P->AIControllerClass, T)) C->Possess(P);
	if (GWorld->bBegun) ShimBegin();
}
bool AActor::Destroy(bool, bool)
{
	if (bShimGone) return false;
	if (bBegun) EndPlay(EEndPlayReason::Destroyed);
	bShimGone = true;
	Destroyed();
	for (UActorComponent* C : Components) C->bShimGone = true;
	if (APawn* P = Cast<APawn>(this); P && P->Controller && !P->IsPlayerControlled()) { AController* C = P->Controller; C->UnPossess(); C->Destroy(); }
	auto Drop = [this](auto& V, auto* What) { V.erase(std::remove(V.begin(), V.end(), What), V.end()); };
	Drop(GWorld->Actors, this);
	if (APawn* P = Cast<APawn>(this)) Drop(GWorld->Pawns, P);
	for (UActorComponent* C : Components) if (UPrimitiveComponent* P = Cast<UPrimitiveComponent>(C)) Drop(GWorld->Triggers, P);
	return true;
}
bool AActor::SetActorLocation(const FVector& L, bool, FHitResult*, ETeleportType)
{
	if (!RootComponent) return false;
	RootComponent->SetWorldLocation(L);
	if (bBegun && Cast<APawn>(this)) GWorld->UpdateOverlaps(this);
	return true;
}
void AActor::CalcCamera(float Delta, FMinimalViewInfo& Out)
{
	if (const UCameraComponent* C = FindComponentByClass<UCameraComponent>()) { C->GetCameraView(Delta, Out); return; }
	Out.Location = GetActorLocation();
	Out.Rotation = GetActorRotation();
}
void APawn::PawnClientRestart()
{
	if (InputComponent) return;
	InputComponent = NewObject<UEnhancedInputComponent>(this);
	SetupPlayerInputComponent(InputComponent);
}
void APlayerController::Possess(APawn* P) { AController::Possess(P); if (P) P->PawnClientRestart(); }
void APlayerController::Tick(float)
{
	ControlRotation = (ControlRotation + RotationInput).GetNormalized();
	ControlRotation.Pitch = FMath::Clamp(ControlRotation.Pitch, PlayerCameraManager->ViewPitchMin, PlayerCameraManager->ViewPitchMax);
	RotationInput = FRotator();
}
void APlayerCameraManager::ShimUpdate(float Delta)
{
	if (bFading)
	{
		FadeLeft = std::max(0.f, FadeLeft - Delta);
		FadeAmount = FadeSeconds > 0.f ? FadeTo + (FadeFrom - FadeTo) * FadeLeft / FadeSeconds : FadeTo;
		if (FadeLeft <= 0.f && !bHold) bFading = false;
	}
	if (AActor* A = GWorld->PlayerController->GetViewTarget()) A->CalcCamera(Delta, View);
}
void USpringArmComponent::TickComponent(float Delta, ELevelTick, FActorComponentTickFunction*)
{
	const APawn* P = Cast<APawn>(ShimOwner);
	FRotator Want = GetComponentRotation();
	if (bUsePawnControlRotation && P && P->Controller) Want = P->Controller->GetControlRotation();
	ShimRotation = Want;
	const FVector Origin = GetComponentLocation() + TargetOffset;
	FVector At = Origin;
	if (bEnableCameraLag && bShimPrimed) At = FMath::VInterpTo(PreviousLocation, At, Delta, CameraLagSpeed);
	PreviousLocation = At;
	bShimPrimed = true;
	At = At - Want.Vector() * TargetArmLength + FRotationMatrix(Want).TransformVector(SocketOffset);
	bShimBlocked = false;
	FHitResult Hit;
	if (bDoCollisionTest && TargetArmLength != 0.f && GWorld->SweepSingleByChannel(Hit, Origin, At, FQuat::Identity, ECC_Camera, FCollisionShape::MakeSphere(ProbeSize)))
	{
		At = Hit.Location;
		bShimBlocked = true;
	}
	ShimEye = At;
}

// ---- queries ------------------------------------------------------------------------------------------------------------
enum : uint32 { WALK = 2, CAMERA = 4, TRACE = 8, LEAF = 64 };          // island.py
uint32 UWorld::MaskOf(ECollisionChannel C) { return C == ECC_Visibility ? TRACE : C == ECC_Camera ? CAMERA : WALK; }
/** A door's leaf is no obstacle to a pawn, but it is an object of the world. */
uint32 UWorld::MaskOf(const FCollisionObjectQueryParams& P) { return P.Has(ECC_WorldStatic) || P.Has(ECC_WorldDynamic) ? (P.Has(ECC_WorldDynamic) ? WALK | LEAF : WALK) : 0; }

bool UWorld::Ray(FHitResult& Hit, const FVector& A, const FVector& B, uint32 Mask) const
{
	++GWork.Rays;
	Hit = FHitResult();
	Hit.TraceStart = A;
	Hit.TraceEnd = B;
	Hit.Location = Hit.ImpactPoint = B;
	const double Far = (B - A).Size();
	if (!Mask || Far <= 0) return false;
	++const_cast<UWorld*>(this)->Queries;
	const FVector D = (B - A) / Far;
	double T;
	int32 Tri, Slot;
	float N[3];
	uint8 Back;
	GKernel.Rays(GKernel.Scene, 1, &A.X, &D.X, &Far, nullptr, Mask, 0, 1, &T, &Hit.ShimItem, &Tri, N, &Slot, &Back);
	if (Hit.ShimItem < 0) return false;
	Hit.bBlockingHit = true;
	Hit.Distance = (float)T;
	Hit.Time = (float)(T / Far);
	Hit.Location = Hit.ImpactPoint = A + D * T;
	FVector Normal(N[0], N[1], N[2]);
	Hit.ImpactNormal = Hit.Normal = (Normal | D) > 0 ? -Normal : Normal;
	Hit.FaceIndex = Back ? -2 : Tri;                      // (-2: from behind)
	return true;
}
bool UWorld::Nearest(const FVector& Centre, double Half, double Reach, uint32 Mask, double& Distance, FVector& OnSegment, FVector& OnSurface, int32& Item) const
{
	Item = -1;
	if (!Mask) return false;
	++const_cast<UWorld*>(this)->Queries;
	const FVector A = Centre - FVector(0, 0, Half), B = Centre + FVector(0, 0, Half);
	const float R = (float)Reach;
	int32 Tri;
	GKernel.Closest(GKernel.Scene, 1, &A.X, &B.X, &R, Mask, 1, &Distance, &Item, &Tri, &OnSegment.X, &OnSurface.X);
	return Item >= 0;
}
bool UWorld::Sweep(FHitResult& Hit, const FVector& A, const FVector& B, const FCollisionShape& S, uint32 Mask) const
{
	if (S.Type == FCollisionShape::Line) return Ray(Hit, A, B, Mask);
	check(S.Type != FCollisionShape::Box);
	++GWork.Sweeps;
	Hit = FHitResult();
	Hit.TraceStart = A;
	Hit.TraceEnd = B;
	Hit.Location = B;
	const double Length = (B - A).Size(), R = S.Radius, Half = S.HalfHeight - S.Radius;
	const FVector D = Length > 0 ? (B - A) / Length : FVector();
	for (double T = 0;;)
	{
		const FVector At = A + D * T;
		double Distance;
		FVector On, Surface;
		int32 Item;
		if (!Nearest(At, Half, std::min(Length - T, 500.0) + R + 1.0, Mask, Distance, On, Surface, Item))
		{
			if (Length - T <= 500.0) return false;
			T += 500.0;
			continue;
		}
		const double Gap = Distance - R;
		const FVector N = (On - Surface).GetSafeNormal();
		if (Gap < 0.05 && (T == 0 ? Gap < -0.05 || (N | D) < -0.01 : (N | D) < -0.01))
		{
			Hit.bBlockingHit = true;
			Hit.bStartPenetrating = T == 0 && Gap < -0.05;
			Hit.ShimItem = Item;
			Hit.Time = Length > 0 ? (float)(T / Length) : 0.f;
			Hit.Distance = (float)T;
			Hit.Location = At;
			Hit.ImpactPoint = Surface;
			Hit.Normal = Hit.ImpactNormal = N;
			Hit.PenetrationDepth = (float)std::max(0.0, -Gap);
			return true;
		}
		if (T >= Length) return false;
		T = std::min(Length, T + std::max(Gap, Gap < 0.05 ? 1.0 : 0.05));
	}
}
double UWorld::Resolve(FVector& Centre, double Radius, double HalfHeight, uint32 Mask, bool bFlat) const
{
	const FVector From = Centre;
	for (int I = 0; I < 6; ++I)
	{
		double Distance;
		FVector On, Surface;
		int32 Item;
		if (!Nearest(Centre, std::max(0.0, HalfHeight - Radius), Radius, Mask, Distance, On, Surface, Item) || Distance > Radius - 0.02) return (Centre - From).Size();
		FVector N = (On - Surface).GetSafeNormal();
		if (N.IsZero()) return -1.0;                      // the axis itself is in the wall
		double Push = Radius - Distance + 0.02;
		if (bFlat)
		{
			if (std::fabs(N.Z) > 0.8) return -1.0;            // under a ceiling, or over something higher than a step
			Push /= N.Size2D();
			N = N.GetSafeNormal2D();
		}
		Centre += N * Push;
	}
	return -1.0;
}
static bool Touches(const APawn* P, const FVector& Centre, double Radius, double Half = 0)
{
	double R = 0, H = 0;
	if (const ACharacter* C = Cast<ACharacter>(P)) { R = C->Capsule->Radius; H = C->Capsule->HalfHeight - R; }
	const FVector D = P->GetActorLocation() - Centre;
	const double Dz = std::max(0.0, std::fabs(D.Z) - H - Half);
	return D.X * D.X + D.Y * D.Y + Dz * Dz < (R + Radius) * (R + Radius);
}
bool UWorld::OverlapMultiByObjectType(TArray<FOverlapResult>& Out, const FVector& At, const FQuat&, const FCollisionObjectQueryParams& O, const FCollisionShape& S, const FCollisionQueryParams& P) const
{
	++GWork.Overlaps;
	Out.Reset();
	if (O.Has(ECC_Pawn)) for (APawn* A : Pawns) if (!P.Ignores(A) && A->bEnableCollision && Touches(A, At, S.Radius, S.HalfHeight - S.Radius)) Out.Add(FOverlapResult{ A, Cast<UPrimitiveComponent>(A->GetRootComponent()) });
	double D;
	FVector On, Surface;
	int32 Item;
	if (Nearest(At, S.HalfHeight - S.Radius, S.Radius, MaskOf(O), D, On, Surface, Item)) Out.Add(FOverlapResult());
	return Out.Num() > 0;
}
bool UWorld::OverlapAnyTestByObjectType(const FVector& At, const FQuat& Q, const FCollisionObjectQueryParams& O, const FCollisionShape& S, const FCollisionQueryParams& P) const
{
	TArray<FOverlapResult> Out;
	return OverlapMultiByObjectType(Out, At, Q, O, S, P);
}
bool UWorld::OverlapBlockingTestByChannel(const FVector& At, const FQuat&, ECollisionChannel C, const FCollisionShape& S, const FCollisionQueryParams&) const
{
	double D;
	FVector On, Surface;
	int32 Item;
	return Nearest(At, S.HalfHeight - S.Radius, S.Radius, MaskOf(C), D, On, Surface, Item);
}
/** Boxes and spheres that report pawns: who came in, who left. Boxes stand upright (yaw only). */
void UWorld::UpdateOverlaps(AActor* Who)
{
	const APawn* P = Cast<APawn>(Who);
	const ACharacter* C = Cast<ACharacter>(Who);
	const double R = C ? C->Capsule->Radius : 0.0, H = C ? C->Capsule->HalfHeight - R : 0.0;
	for (UPrimitiveComponent* T : std::vector<UPrimitiveComponent*>(Triggers))
	{
		if (T->bShimGone || Who->bShimGone) continue;
		bool bIn = Who->bEnableCollision && T->IsQueryCollisionEnabled() && T->GetCollisionResponseToChannel(ECC_Pawn) == ECR_Overlap;
		if (bIn)
		{
			const FTransform X = T->GetComponentTransform();
			const FVector L = X.InverseTransformPositionNoScale(Who->GetActorLocation());
			if (const UBoxComponent* B = Cast<UBoxComponent>(T))
			{
				const FVector E = B->GetScaledBoxExtent();
				const double Dx = std::max(0.0, std::fabs(L.X) - E.X), Dy = std::max(0.0, std::fabs(L.Y) - E.Y), Dz = std::max(0.0, std::fabs(L.Z) - E.Z - H);
				bIn = Dx * Dx + Dy * Dy + Dz * Dz <= R * R;
			}
			else if (const USphereComponent* S = Cast<USphereComponent>(T)) bIn = Touches(P, X.T, S->Radius);
		}
		const bool bWas = T->ShimInside.count(Who) != 0;
		if (bIn == bWas) continue;
		UPrimitiveComponent* Body = Cast<UPrimitiveComponent>(Who->GetRootComponent());
		if (bIn) { T->ShimInside.insert(Who); T->OnComponentBeginOverlap.Broadcast(T, Who, Body, 0, false, FHitResult()); }
		else { T->ShimInside.erase(Who); T->OnComponentEndOverlap.Broadcast(T, Who, Body, 0); }
	}
}

// ---- walking ------------------------------------------------------------------------------------------------------------
void UCharacterMovementComponent::CalcVelocity(float Delta, float Friction, float Braking)
{
	const float Max = GetMaxSpeed(), Analog = MaxAcceleration > 0.f ? FMath::Clamp((float)(Acceleration.Size() / MaxAcceleration), 0.f, 1.f) : 0.f;
	const float MaxInput = std::max(Max * Analog, MinAnalogWalkSpeed);
	auto Over = [this](float M) { return Velocity.SizeSquared() > M * M * 1.01; };
	const bool bNone = Acceleration.IsZero(), bOver = Over(MaxInput);
	if (bNone || bOver)
	{
		const FVector Old = Velocity;
		const float F = std::max(0.f, (bUseSeparateBrakingFriction ? BrakingFriction : Friction) * BrakingFrictionFactor);
		if (!Velocity.IsZero() && (F > 0.f || Braking > 0.f))
		{
			const FVector Brake = Braking > 0.f ? Velocity.GetSafeNormal() * -Braking : FVector();
			for (float Left = Delta; Left > 1e-6f;)
			{
				const float Dt = Left > 1.f / 33.f ? std::min(1.f / 33.f, Left * 0.5f) : Left;
				Left -= Dt;
				Velocity += (Velocity * -F + Brake) * Dt;
				if ((Velocity | Old) <= 0) { Velocity = FVector(); break; }
			}
			if (Velocity.SizeSquared() <= (Braking > 0.f ? 100.0 : 1e-4)) Velocity = FVector();
		}
		if (bOver && Velocity.SizeSquared() < MaxInput * MaxInput && (Acceleration | Old) > 0) Velocity = Old.GetSafeNormal() * MaxInput;
	}
	else
	{
		const FVector Dir = Acceleration.GetSafeNormal();
		Velocity = Velocity - (Velocity - Dir * Velocity.Size()) * std::min(Delta * Friction, 1.f);
	}
	if (!bNone)
	{
		const double Cap = Over(MaxInput) ? Velocity.Size() : MaxInput;
		Velocity = (Velocity + Acceleration * Delta).GetClampedToMaxSize(Cap);
	}
}
void UCharacterMovementComponent::FindFloor(const FVector& At, FFindFloorResult& Out) const
{
	const ACharacter* Who = Cast<ACharacter>(ShimOwner);
	const double R = Who->Capsule->Radius, Feet = At.Z - Who->Capsule->HalfHeight;
	Out = FFindFloorResult();
	auto Probe = [&](double X, double Y)
	{
		FHitResult Hit;
		const FVector Top(At.X + X, At.Y + Y, Feet + MaxStepHeight);
		if (!GWorld->Ray(Hit, Top, Top - FVector(0, 0, 2 * MaxStepHeight + 4.0), WALK) || Hit.FaceIndex == -2) return;
		const bool bWalk = Hit.ImpactNormal.Z >= WalkableFloorZ;
		if (Out.bBlockingHit && (Out.bWalkableFloor > bWalk || (Out.bWalkableFloor == bWalk && Out.HitResult.ImpactPoint.Z >= Hit.ImpactPoint.Z))) return;
		Out.bBlockingHit = true;
		Out.bWalkableFloor = bWalk;
		Out.HitResult = Hit;
		Out.FloorDist = (float)(Feet - Hit.ImpactPoint.Z);
	};
	Probe(0, 0);
	// beside an edge the round end of the capsule rests on it, a little lower than on the flat
	const FFindFloorResult Middle = Out;
	if (Middle.bWalkableFloor && CurrentFloor.bBlockingHit && CurrentFloor.HitResult.ImpactPoint.Z - Middle.HitResult.ImpactPoint.Z < 12) return;
	for (int I = 0; I < 8; ++I) Probe(0.5 * R * std::cos(I * 0.785398), 0.5 * R * std::sin(I * 0.785398));
	const double Sunk = R * (1 - std::sqrt(0.75));
	if (Middle.bWalkableFloor && (!Out.bWalkableFloor || Out.HitResult.ImpactPoint.Z - Middle.HitResult.ImpactPoint.Z < 12)) Out = Middle;     // (a slope, not an edge)
	else if (Out.bBlockingHit && Middle.bBlockingHit) { Out.HitResult.ImpactPoint.Z -= Sunk; Out.FloorDist += (float)Sunk; }
}
void UCharacterMovementComponent::TickComponent(float Delta, ELevelTick, FActorComponentTickFunction*)
{
	ACharacter* Who = Cast<ACharacter>(ShimOwner);
	if (!Who || Delta <= 0.f || MovementMode == MOVE_None) return;
	const double R = Who->Capsule->Radius, Half = Who->Capsule->HalfHeight;
	const FVector Input = Who->ConsumeMovementInputVector();
	LastInput = Input;
	FVector Wish = Input;
	if (MovementMode != MOVE_Flying) Wish.Z = 0;
	Acceleration = Wish.GetClampedToMaxSize(1.0) * MaxAcceleration;
	FVector At = Who->GetActorLocation();
	const FVector Began = At;

	if (Who->bPressedJump && MovementMode == MOVE_Walking)
	{
		Velocity.Z = std::max((double)JumpZVelocity, Velocity.Z);
		SetMovementMode(MOVE_Falling);
		Who->bPressedJump = false;
	}
	if (MovementMode == MOVE_Walking)
	{
		Velocity.Z = 0;
		CalcVelocity(Delta, GroundFriction, BrakingDecelerationWalking);
		const FVector Move = Velocity * Delta;
		const int Steps = std::max(1, (int)std::ceil(Move.Size() / 8.0));
		for (int I = 0; I < Steps && MovementMode == MOVE_Walking; ++I)
		{
			FVector Next = At + Move / Steps;
			// what a step cannot climb: the capsule from the step height up
			const double Low = Next.Z - Half + MaxStepHeight, High = Next.Z + Half;
			FVector Body(Next.X, Next.Y, (Low + High) / 2);
			const double Pushed = GWorld->Resolve(Body, R, (High - Low) / 2, WALK, true);
			if (Pushed > 0) ++ShimBumps;
			if (Pushed < 0)
			{
				// caught: step back, unless it was in there already (then it may only walk out)
				FVector Was(At.X, At.Y, Body.Z);
				++ShimBumps;
				if (GWorld->Resolve(Was, R, (High - Low) / 2, WALK, true) >= 0) break;
				Body = FVector(Next.X, Next.Y, Body.Z);
			}
			for (const APawn* P : GWorld->Pawns)              // pawns block each other
			{
				const ACharacter* O = Cast<ACharacter>(P);
				if (!O || O == Who || std::fabs(O->GetActorLocation().Z - Next.Z) > Half + O->Capsule->HalfHeight) continue;
				const FVector D = FVector(Body.X, Body.Y, 0) - FVector(O->GetActorLocation().X, O->GetActorLocation().Y, 0);
				const double Want = R + O->Capsule->Radius, Is = D.Size();
				if (Is < Want && Is > 1e-3) { const FVector Out = D / Is * (Want - Is); Body.X += Out.X; Body.Y += Out.Y; }
			}
			Next = FVector(Body.X, Body.Y, Next.Z);
			FFindFloorResult Floor;
			FindFloor(Next, Floor);
			if (!Floor.bBlockingHit) { At = Next; SetMovementMode(MOVE_Falling); break; }
			if (!Floor.bWalkableFloor)
			{
				if (Floor.FloorDist < 1.0) { ++ShimBumps; if (CurrentFloor.bBlockingHit) break; }  // too steep to go up
				At = Next;
				SetMovementMode(MOVE_Falling);
				break;
			}
			CurrentFloor = Floor;
			const double Slope = R * (1.0 / std::max(Floor.HitResult.ImpactNormal.Z, 0.2) - 1.0);
			At = FVector(Next.X, Next.Y, Floor.HitResult.ImpactPoint.Z + Half + 2.15 + Slope);
		}
		if (MovementMode == MOVE_Walking) Velocity = FVector((At.X - Began.X) / Delta, (At.Y - Began.Y) / Delta, 0);
	}
	else
	{
		const bool bFall = MovementMode == MOVE_Falling;
		const double Vz = Velocity.Z;
		if (bFall)
		{
			Acceleration *= AirControl * (Velocity.Size2D() < 25.0 ? 2.f : 1.f);
			Velocity.Z = 0;
			CalcVelocity(Delta, FallingLateralFriction, BrakingDecelerationFalling);
			Velocity.Z = std::max(Vz + GetGravityZ() * Delta, -4000.0);
		}
		else CalcVelocity(Delta, 0.5f * 0.3f, BrakingDecelerationFlying);
		const FVector Move = Velocity * Delta;
		const int Steps = std::max(1, (int)std::ceil(Move.Size() / 12.0));
		for (int I = 0; I < Steps; ++I)
		{
			const FVector Old = At;
			At += Move / Steps;
			FHitResult Hit;
			if (bFall && Move.Z <= 0)
			{
				const FVector Top(At.X, At.Y, Old.Z - Half + 20.0);
				if (GWorld->Ray(Hit, Top, FVector(At.X, At.Y, At.Z - Half - 1.0), WALK) && Hit.FaceIndex != -2 && Hit.ImpactNormal.Z >= WalkableFloorZ)
				{
					At.Z = Hit.ImpactPoint.Z + Half + 2.15;
					Who->Landed(Hit);
					Velocity.Z = 0;
					SetMovementMode(MOVE_Walking);
					FindFloor(At, CurrentFloor);
					break;
				}
			}
			const FVector Before = At;
			if (GWorld->Resolve(At, R, Half, WALK, false) < 0) { At = Old; Velocity = FVector(); break; }
			const FVector Out = At - Before;
			if (!Out.IsNearlyZero()) { ++ShimBumps; const FVector N = Out.GetSafeNormal(); if ((Velocity | N) < 0) Velocity -= N * (Velocity | N); }
		}
	}
	if (bOrientRotationToMovement && Acceleration.SizeSquared2D() > 1e-4)
	{
		FRotator Now = Who->GetActorRotation();
		Now.Yaw = FMath::FixedTurn((float)Now.Yaw, (float)Acceleration.Rotation().Yaw, (float)RotationRate.Yaw * Delta);
		Who->SetActorRotation(FRotator(0, Now.Yaw, 0));
	}
	if (!(At == Began)) Who->SetActorLocation(At);
}

// ---- the world ----------------------------------------------------------------------------------------------------------
AActor* UWorld::ShimSpawn(UClass* C, const FTransform& T, const FActorSpawnParameters& P)
{
	if (!C || !C->Make) return nullptr;
	AActor* A = Cast<AActor>(ShimMake<UObject>(this, P.Name, C));
	if (!A) return nullptr;
	A->Owner = P.Owner;
	A->Instigator = P.Instigator;
	FTransform At = T;
	if (ACharacter* Who = Cast<ACharacter>(A); Who && P.SpawnCollisionHandlingOverride != ESpawnActorCollisionHandlingMethod::AlwaysSpawn)
	{
		FVector Free = At.T;                              // out of what it would stand in, if a little push is enough
		if (Resolve(Free, Who->Capsule->Radius, Who->Capsule->HalfHeight, WALK, false) > 0) At.T = Free;
	}
	Actors.push_back(A);
	if (APawn* Who = Cast<APawn>(A)) Pawns.push_back(Who);
	A->SetActorTransform(At);
	if (!P.bDeferConstruction) A->FinishSpawning(At);
	return A;
}
void UWorld::ShimBeginPlay()
{
	bBegun = true;
	for (auto& [C, S] : Subsystems) static_cast<UWorldSubsystem*>(S)->OnWorldBeginPlay(*this);
	for (AActor* A : std::vector<AActor*>(Actors)) A->ShimBegin();
}
/** Off, all counts as seen. On (perf.py): what lies within 60 degrees of where the camera looks. */
bool GShimSight = false;
bool UPrimitiveComponent::WasRecentlyRendered(float) const
{
	if (!GShimSight || !GWorld->PlayerController) return true;
	const FMinimalViewInfo& V = GWorld->PlayerController->PlayerCameraManager->View;
	const FVector To = GetComponentLocation() - V.Location;
	const double Away = To.Size();
	return Away < 1500.0 || FVector::DotProduct(To / Away, FQuat(V.Rotation).GetAxisX()) > 0.5;
}
void UWorld::ShimTick(float Dt)
{
	Delta = Dt;
	Seconds += Dt;
	++GFrameCounter;
	if (PlayerController) PlayerController->Tick(Dt);
	for (AActor* A : std::vector<AActor*>(Actors))
	{
		if (A->bShimGone || !A->bBegun) continue;
		// a character's movement runs before its actor; every other component after it
		for (int Late = 0; Late < 2; ++Late)
		{
			if (Late && A->PrimaryActorTick.bCanEverTick && A->PrimaryActorTick.bShimOn && A != PlayerController)
			{
				float& Left = A->PrimaryActorTick.ShimLeft;
				Left += Dt;
				if (Left >= A->PrimaryActorTick.TickInterval) { const float Since = Left; Left = 0.f; ++GWork.ActorTicks; A->Tick(A->PrimaryActorTick.TickInterval > 0.f ? Since : Dt); }
			}
			for (size_t I = 0; I < A->Components.size() && !A->bShimGone; ++I)
			{
				UActorComponent* C = A->Components[I];
				if (C->PrimaryComponentTick.bCanEverTick && C->PrimaryComponentTick.bShimOn && !C->bShimGone && (Cast<UMovementComponent>(C) == nullptr) == (Late == 1))
				{
					// (as the engine does: a tick with an interval is given all the time since its last)
					FTickFunction& F = C->PrimaryComponentTick;
					F.ShimLeft += Dt;
					if (F.ShimLeft < F.TickInterval) continue;
					const float Since = F.TickInterval > 0.f ? F.ShimLeft : Dt;
					F.ShimLeft = 0.f;
					++GWork.ComponentTicks;
					C->TickComponent(Since, LEVELTICK_All, &C->PrimaryComponentTick);
				}
			}
		}
		if (A->ShimLife > 0.f && GetTimeSeconds() - A->ShimBirth > A->ShimLife) A->Destroy();
	}
	Timers.Tick(Dt);
	for (auto& [C, S] : Subsystems) if (UTickableWorldSubsystem* T = Cast<UTickableWorldSubsystem>(S); T && T->IsTickable()) T->Tick(Dt);
	if (PlayerController) PlayerController->PlayerCameraManager->ShimUpdate(Dt);
	FTSTicker::GetCoreTicker().Tick(Dt);
}
UObject* FSubsystemCollectionBase::InitializeDependency(UClass* C)
{
	if (!C || !C->Make) return nullptr;
	const bool bGame = C->IsChildOf(UGameInstanceSubsystem::StaticClass());
	auto& All = bGame ? Game->Subsystems : World->Subsystems;
	if (auto It = All.find(C); It != All.end()) return It->second;
	USubsystem* S = static_cast<USubsystem*>(ShimMake<UObject>(bGame ? (UObject*)Game : World, FString(), C));
	if (!S->ShouldCreateSubsystem(bGame ? (UObject*)Game : World)) return nullptr;
	All[C] = S;
	S->Initialize(*this);
	return S;
}
