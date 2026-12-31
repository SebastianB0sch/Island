// What the checks can do with the game: one entry point that takes and gives JSON, and stand-ins for the parts of a
// student that are looks and sound only (avatar, motorcycle, footsteps).
#include "WorldShim.h"
#include "WorldShimKernel.h"
#include "DAAvatarComponent.h"
#include "DAHUD.h"
#include "DAIslandManager.h"
#include "DAIslandSubsystem.h"
#include "DALifeActors.h"
#include "DALocationVolume.h"
#include "DAMotorcycleComponent.h"
#include "DAMovementAudioComponent.h"
#include "DAMusicSubsystem.h"
#include "DAGraphics.h"
#include "DANpcDirector.h"
#include "DANpcSpawnPoint.h"
#include "DAStudentCharacter.h"
#include "DAStudentNPC.h"
#include "DAWorldActors.h"

// ---- looks and sound: only what the world code reads back ----------------------------------------------------------------
UDAAvatarComponent::UDAAvatarComponent() {}
void UDAAvatarComponent::BeginPlay() { Super::BeginPlay(); }
void UDAAvatarComponent::TickComponent(float, ELevelTick, FActorComponentTickFunction*) {}
void UDAAvatarComponent::SetDorm(EDADorm D) { Dorm = D; }
float UDAAvatarComponent::GetStandingHeight() const { return 175.f * BodyScale; }
void UDAAvatarComponent::SetSkeletalTickEnabled(bool) {}
void UDAAvatarComponent::SetFineDetail(bool) {}
void UDAAvatarComponent::SetTalking(bool b) { bSpeaking = b; }
void UDAAvatarComponent::SetLookAt(const FVector&, bool b) { bAttending = b; }
void UDAAvatarComponent::SetEmotion(FName, float) {}
float UDAAvatarComponent::GetLocomotionPhase() const { return 0.f; }
float UDAAvatarComponent::GetLocomotionCadence() const { return 0.f; }
// (the graphics card: Tools/tests/test_graphics.py)
void DAGraphics::Start() {}
bool UDAAvatarComponent::PlayGesture(FName State) { ActiveGesture = State; return true; }

UDAMotorcycleComponent::UDAMotorcycleComponent() { RiderMount = CreateDefaultSubobject<USceneComponent>(TEXT("RiderMount")); RiderMount->SetupAttachment(this); }
void UDAMotorcycleComponent::BeginPlay() { Super::BeginPlay(); }
void UDAMotorcycleComponent::SetDeployed(bool b) { bDeployed = b; }
void UDAMotorcycleComponent::SetPaint(const FLinearColor& C) { Paint = C; }
void UDAMotorcycleComponent::UpdateRide(float, const FDABikePose& P) { LeanShown = P.Lean; LastForwardSpeed = P.ForwardSpeed; }
void UDAMotorcycleComponent::GetRiderTargets(FDARiderTargets&) const {}

class FDAMovementAudioState {};
UDAMovementAudioComponent::UDAMovementAudioComponent(const FObjectInitializer& O) : Super(O) {}
UDAMovementAudioComponent::~UDAMovementAudioComponent() {}
void UDAMovementAudioComponent::BeginPlay() { Super::BeginPlay(); }
void UDAMovementAudioComponent::EndPlay(const EEndPlayReason::Type R) { Super::EndPlay(R); }
void UDAMovementAudioComponent::TickComponent(float, ELevelTick, FActorComponentTickFunction*) {}
bool UDAMovementAudioComponent::Init(int32&) { return true; }
ISoundGeneratorPtr UDAMovementAudioComponent::CreateSoundGenerator(const FSoundGeneratorInitParams&) { return nullptr; }

// ---- commands -------------------------------------------------------------------------------------------------------------
void ShimRegister();
typedef const FJsonObject& FArgs;
static std::string GAnswer;

static double Num(FArgs A, const char* K, double Else = 0) { double V; return A.TryGetNumberField(K, V) ? V : Else; }
static std::string Str(FArgs A, const char* K) { FString V; return A.TryGetStringField(K, V) ? std::string(*V) : std::string(); }
static bool Flag(FArgs A, const char* K, bool Else = false) { bool V; return A.TryGetBoolField(K, V) ? V : Else; }
static const TArray<TSharedPtr<FJsonValue>>& List(FArgs A, const char* K) { static const TArray<TSharedPtr<FJsonValue>> None; const TArray<TSharedPtr<FJsonValue>>* V = nullptr; return A.TryGetArrayField(K, V) && V ? *V : None; }
static FVector Vec(FArgs A, const char* K) { const auto& V = List(A, K); return V.Num() < 3 ? FVector() : FVector(V[0]->AsNumber(), V[1]->AsNumber(), V[2]->AsNumber()); }
static std::string Out(const FVector& V) { return ShimNumbers({ V.X, V.Y, V.Z }); }
static std::string Out(const FRotator& V) { return ShimNumbers({ V.Pitch, V.Yaw, V.Roll }); }

/** Objects by the number Python knows them by. */
static std::vector<UObject*> GObjects;
static std::map<const UObject*, int> GNumber;
static int NumberOf(UObject* O)
{
	if (!O) return -1;
	auto [It, bNew] = GNumber.try_emplace(O, (int)GObjects.size());
	if (bNew) GObjects.push_back(O);
	return It->second;
}
static UObject* Object(FArgs A, const char* K = "id")
{
	const int I = (int)Num(A, K, -1);
	return I >= 0 && I < (int)GObjects.size() ? GObjects[I] : nullptr;
}
template <class T> static T& The(FArgs A)
{
	T* O = Cast<T>(Object(A));
	if (!O) throw std::string("no such object of the wanted class: ") + Str(A, "do");
	return *O;
}
static ADAStudentCharacter& Player()
{
	ADAStudentCharacter* P = GWorld->PlayerController ? Cast<ADAStudentCharacter>(GWorld->PlayerController->GetPawn()) : nullptr;
	if (!P) throw std::string("no player");
	return *P;
}
static UDAIslandSubsystem& Island() { return *GWorld->GetSubsystem<UDAIslandSubsystem>(); }

static std::string Known(const UObject* O, const std::string& Name)
{
	if (Name == "gone") return O->bShimGone ? "true" : "false";
	if (Name == "name") return ShimQuote(*O->GetName());
	if (Name == "class") return ShimQuote(*O->GetClass()->GetName());
	if (const AActor* A = Cast<AActor>(O))
	{
		if (Name == "location") return Out(A->GetActorLocation());
		if (Name == "rotation") return Out(A->GetActorRotation());
		if (Name == "velocity") return Out(A->GetVelocity());
	}
	if (const ACharacter* C = Cast<ACharacter>(O))
	{
		const UCharacterMovementComponent* M = C->Movement;
		if (Name == "mode") return std::to_string((int)(EMovementMode)M->MovementMode);
		if (Name == "bumps") return std::to_string(M->ShimBumps);
		if (Name == "half_height") return std::to_string(C->Capsule->HalfHeight);
		if (Name == "capsule_radius") return std::to_string(C->Capsule->Radius);
		if (Name == "max_walk_speed") return std::to_string(M->MaxWalkSpeed);
		if (Name == "landings") return std::to_string(C->ShimLandings);
		if (Name == "floor_item") return std::to_string(M->CurrentFloor.HitResult.ShimItem);
	}
	return "";
}
static std::string Get(const UObject* O, const std::string& Name)
{
	if (std::string K = Known(O, Name); !K.empty()) return K;
	if (const FShimProperty* P = O->GetClass()->Find(Name)) return P->Get(O);
	throw *O->GetClass()->GetName() + std::string(" has no ") + Name;
}

static AActor* Spawn(FArgs A)
{
	const std::string Kind = Str(A, "kind");
	auto It = UClass::All().find("A" + Kind);
	if (It == UClass::All().end()) throw "no class A" + Kind;
	const auto& R = List(A, "rotation");
	const FRotator Turn(R.Num() ? R[0]->AsNumber() : 0, R.Num() ? R[1]->AsNumber() : 0, R.Num() ? R[2]->AsNumber() : 0);
	const FVector Scale = List(A, "scale").Num() ? Vec(A, "scale") : FVector(1, 1, 1);
	FActorSpawnParameters P;
	P.Name = FString(Str(A, "name"));
	P.bDeferConstruction = true;
	P.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	const FTransform X(Turn, Vec(A, "location"), Scale);
	AActor* O = GWorld->ShimSpawn(It->second, X, P);
	for (const auto& T : List(A, "tags")) O->Tags.Add(FName(T->AsString()));
	O->bHidden = Flag(A, "hidden");
	const TSharedPtr<FJsonObject>* Props = nullptr;
	if (A.TryGetObjectField("props", Props) && Props) for (const auto& [Name, V] : (*Props)->Values)
	{
		const FShimProperty* Q = O->GetClass()->Find(*Name);
		if (!Q || !Q->Set(O, *V)) throw Kind + " takes no " + *Name;
	}
	if (ADAFloatingActor* F = Cast<ADAFloatingActor>(O)) F->Mesh->SetStaticMesh(LoadObject<UStaticMesh>(nullptr, Str(A, "mesh").c_str()));
	if (ALight* L = Cast<ALight>(O); L && L->Light)
	{
		L->Light->SetIntensity((float)Num(A, "intensity", 1));
		L->Light->SetVisibility(Flag(A, "visible", true));
	}
	O->FinishSpawning(X);
	return O;
}

static std::string Begin(FArgs)
{
	GWorld->ShimBeginPlay();
	return "true";
}
/** A new world with its subsystems; the old one is left behind. */
extern bool GShimSight;
static std::string World(FArgs A)
{
	GShimSight = false;
	GObjects.clear();
	GNumber.clear();
	FTSTicker::GetCoreTicker().Entries.clear();
	FWorldLog::Lines().clear();
	ShimSounds().clear();
	ShimSaved().clear();
	std::srand((unsigned)Num(A, "seed", 1));
	FCommandLine::Line() = Str(A, "flags").c_str();
	GWorld = ShimMake<UWorld>(nullptr, "World");
	GWorld->Game = ShimMake<UGameInstance>(nullptr, "Game");
	FSubsystemCollectionBase Made;
	Made.Game = GWorld->Game;
	Made.World = GWorld;
	// The deck, inventory and calendar subsystems register with these two in Initialize and do nothing if they are not there
	// yet: the game relies on Unreal making them first (UDADeckLogic::Initialize calls no InitializeDependency).
	for (const char* First : { "UDASaveSubsystem", "UDAProfileSubsystem" }) Made.InitializeDependency(UClass::All().at(First));
	for (UClass* Kind : { UGameInstanceSubsystem::StaticClass(), UWorldSubsystem::StaticClass() })
		for (auto& [Name, C] : std::map<std::string, UClass*>(UClass::All()))
			if (C != Kind && C->IsChildOf(Kind) && C->Make && C != UTickableWorldSubsystem::StaticClass() && (Name.substr(0, 3) == "UDA" || (Name.substr(0, 5) == "UCard" && Flag(A, "cards")))) Made.InitializeDependency(C);
	return "true";
}
static std::string MakePlayer(FArgs A)
{
	FActorSpawnParameters P;
	APlayerController* PC = GWorld->SpawnActor<APlayerController>(P);
	PC->PlayerCameraManager = GWorld->SpawnActor<APlayerCameraManager>(P);
	ADAHUD* H = GWorld->SpawnActor<ADAHUD>(P);
	H->PlayerOwner = PC;
	PC->MyHUD = H;
	GWorld->PlayerController = PC;
	const FRotator R(0, Num(A, "yaw"), 0);
	ADAStudentCharacter* S = GWorld->SpawnActor<ADAStudentCharacter>(ADAStudentCharacter::StaticClass(), FTransform(R, Vec(A, "location")), P);
	PC->Possess(S);
	return "{\"player\": " + std::to_string(NumberOf(S)) + ", \"hud\": " + std::to_string(NumberOf(H)) + "}";
}
static std::string Tick(FArgs A)
{
	const float Dt = (float)Num(A, "dt", 1.0 / 60);
	for (int I = 0, N = (int)Num(A, "count", 1); I < N; ++I) GWorld->ShimTick(Dt);
	return std::to_string(GWorld->Seconds);
}
/** Ticks and writes down properties of some objects every so often: [step][object][property]. */
static std::string Watch(FArgs A)
{
	const float Dt = (float)Num(A, "dt", 1.0 / 60);
	const int Every = (int)Num(A, "every", 1);
	std::string S = "[";
	for (int I = 0, N = (int)Num(A, "count", 1); I < N; ++I)
	{
		GWorld->ShimTick(Dt);
		if ((I + 1) % Every) continue;
		S += S.size() > 1 ? ",[" : "[";
		bool bFirst = true;
		for (const auto& O : List(A, "ids"))
		{
			S += bFirst ? "[" : ",[";
			bFirst = false;
			for (int32 K = 0; K < List(A, "names").Num(); ++K) S += (K ? "," : "") + Get(GObjects.at((int)O->AsNumber()), *List(A, "names")[K]->AsString());
			S += "]";
		}
		S += "]";
	}
	return S + "]";
}
static std::string Read(FArgs A)
{
	std::string S = "[";
	for (const auto& N : List(A, "names")) S += (S.size() > 1 ? "," : "") + Get(Object(A), *N->AsString());
	return S + "]";
}
static std::string Write(FArgs A)
{
	UObject* O = Object(A);
	const TSharedPtr<FJsonObject>* Props = nullptr;
	if (A.TryGetObjectField("props", Props)) for (const auto& [Name, V] : (*Props)->Values)
	{
		const FShimProperty* P = O->GetClass()->Find(*Name);
		if (!P || !P->Set(O, *V)) throw *O->GetClass()->GetName() + std::string(" takes no ") + *Name;
	}
	return "true";
}
static std::string Place(FArgs A)
{
	AActor& O = The<AActor>(A);
	O.SetActorLocationAndRotation(Vec(A, "location"), FRotator(0, Num(A, "yaw"), 0), false, nullptr, ETeleportType::TeleportPhysics);
	if (ACharacter* C = Cast<ACharacter>(&O)) C->Movement->StopMovementImmediately();
	if (APawn* P = Cast<APawn>(&O); P && P->Controller && Flag(A, "look", true)) P->Controller->SetControlRotation(FRotator(Num(A, "pitch"), Num(A, "yaw"), 0));
	return "true";
}
static std::string Input(FArgs A)
{
	UEnhancedInputComponent* I = Cast<UEnhancedInputComponent>(Player().InputComponent);
	const std::string When = Str(A, "event");
	const ETriggerEvent E = When == "started" ? ETriggerEvent::Started : When == "completed" ? ETriggerEvent::Completed : ETriggerEvent::Triggered;
	return std::to_string(I->Fire(("IA_" + Str(A, "action")).c_str(), E, FInputActionValue(Num(A, "x", 1), Num(A, "y"))));
}
/** Walks the player towards points as the stick would, facing the camera that way, until it is there or the time is up:
 *  the point reached last and where the feet went. */
static std::string Walk(FArgs A)
{
	ADAStudentCharacter& P = Player();
	UEnhancedInputComponent* I = Cast<UEnhancedInputComponent>(P.InputComponent);
	const float Dt = (float)Num(A, "dt", 1.0 / 60);
	const double Near = Num(A, "near", 30), Limit = Num(A, "seconds", 20);
	const auto& Points = List(A, "points");
	int Reached = 0;
	double Took = 0;
	std::string Path = "[";
	for (int32 K = 0; K < Points.Num(); ++K)
	{
		const auto& Q = Points[K]->AsArray();
		const FVector To(Q[0]->AsNumber(), Q[1]->AsNumber(), 0);
		double Left = Limit;
		for (int N = 0;; ++N)
		{
			FVector D = To - P.GetActorLocation();
			D.Z = 0;
			if (D.Size() < Near) { ++Reached; break; }
			if ((Left -= Dt) < 0) break;
			P.Controller->SetControlRotation(FRotator(P.Controller->GetControlRotation().Pitch, D.Rotation().Yaw, 0));
			I->Fire("IA_MoveForward", ETriggerEvent::Triggered, FInputActionValue(1));
			GWorld->ShimTick(Dt);
			Took += Dt;
			if (N % 6 == 0) Path += (Path.size() > 1 ? "," : "") + Out(P.GetActorLocation() - FVector(0, 0, P.GetCapsuleComponent()->GetScaledCapsuleHalfHeight()));
		}
		if (Reached <= K) break;
	}
	return "{\"reached\": " + std::to_string(Reached) + ", \"seconds\": " + std::to_string(Took) + ", \"path\": " + Path + "]}";
}
static std::string Camera(FArgs)
{
	const FMinimalViewInfo& V = GWorld->PlayerController->PlayerCameraManager->View;
	const USpringArmComponent* B = Player().CameraBoom;
	return "{\"eye\": " + Out(V.Location) + ", \"rotation\": " + Out(V.Rotation) + ", \"fov\": " + std::to_string(V.FOV) + ", \"arm\": " + std::to_string(B->TargetArmLength)
		+ ", \"origin\": " + Out(B->GetComponentLocation()) + ", \"blocked\": " + (B->bShimBlocked ? "true" : "false")
		+ ", \"fade\": " + std::to_string(GWorld->PlayerController->PlayerCameraManager->FadeAmount) + "}";
}
static std::string Log(FArgs A)
{
	std::string S = "[";
	for (const auto& L : FWorldLog::Lines()) S += (S.size() > 1 ? "," : "") + std::string("[") + std::to_string(L.Level) + "," + ShimQuote(L.Text) + "]";
	if (Flag(A, "clear", true)) FWorldLog::Lines().clear();
	return S + "]";
}
static std::string All(FArgs A)
{
	std::string S = "[";
	for (AActor* O : GWorld->Actors) if (("A" + Str(A, "kind")) == *O->GetClass()->GetName()) S += (S.size() > 1 ? "," : "") + std::to_string(NumberOf(O));
	return S + "]";
}
/** Any query the game makes, for checks of the shim itself. */
static std::string Query(FArgs A)
{
	const std::string What = Str(A, "shape");
	const FCollisionShape S = What == "line" ? FCollisionShape() : FCollisionShape::MakeCapsule((float)Num(A, "radius"), (float)Num(A, "half", Num(A, "radius")));
	FHitResult H;
	const bool b = GWorld->Sweep(H, Vec(A, "from"), Vec(A, "to"), S, (uint32)Num(A, "mask", 2));
	return std::string("{\"hit\": ") + (b ? "true" : "false") + ", \"location\": " + Out(H.Location) + ", \"normal\": " + Out(H.ImpactNormal) + ", \"item\": " + std::to_string(H.ShimItem)
		+ ", \"inside\": " + (H.bStartPenetrating ? "true" : "false") + "}";
}
static std::string Transform(FArgs A)
{
	const FTransform X = FTransform(FRotator(Vec(A, "rotation").X, Vec(A, "rotation").Y, Vec(A, "rotation").Z), Vec(A, "location"), FVector(1, 1, 1));
	const FRotator Back(X.Q);
	return "{\"axes\": [" + Out(X.Q.GetAxisX()) + "," + Out(X.Q.GetAxisY()) + "," + Out(X.Q.GetAxisZ()) + "], \"rotator\": " + Out(Back) + "}";
}

// -- doors
static std::string Leaves(FArgs A)
{
	ADADoor& D = The<ADADoor>(A);
	std::string S = "[";
	for (UStaticMeshComponent* L : { D.LeafA.Get(), D.LeafB.Get() })
	{
		if (!L->GetStaticMesh() || !L->IsVisible()) continue;
		const FTransform X = L->GetComponentTransform();
		S += (S.size() > 1 ? ",[" : "[") + Out(X.T) + "," + Out(X.Q.GetAxisX() * X.S.X) + "," + Out(X.Q.GetAxisY() * X.S.Y) + "," + Out(X.Q.GetAxisZ() * X.S.Z) + "]";
	}
	return S + "]";
}
/** Someone comes to every door from both sides (`from` cm away) and stays until it is open, then leaves; what the door did:
 *  [side, seconds until open or -1, seconds until shut or -1, the leaves every `every` ticks while it opened]. */
static std::string TryDoors(FArgs A)
{
	const float Dt = (float)Num(A, "dt", 0.04);
	const int Every = (int)Num(A, "every", 3);
	const double From = Num(A, "from", 150);
	ADAStudentCharacter& P = Player();
	P.Movement->DisableMovement();
	const double Half = P.Capsule->HalfHeight;
	std::string S = "[";
	for (const auto& V : List(A, "ids"))
	{
		ADADoor& D = *CastChecked<ADADoor>(GObjects.at((int)V->AsNumber()));
		FJsonObject Me;
		Me.SetNumberField("id", V->AsNumber());
		S += S.size() > 1 ? ",[" : "[";
		for (const int Side : { 1, -1 })
		{
			if (D.Alpha > 0.f)                                       // (whoever came to its neighbour opened it)
			{
				P.SetActorLocation(D.GetActorLocation() + FVector(0, 0, 3000));
				for (float T = 0; T < 4 && D.Alpha > 0.f; T += Dt) GWorld->ShimTick(Dt);
			}
			P.SetActorLocation(D.GetActorTransform().TransformPosition(FVector(0, Side * From, Half + 3)));
			std::string Poses = "[";
			double Open = -1, Shut = -1, T = 0;
			for (int I = 0; T < 4 && Open < 0; ++I)
			{
				GWorld->ShimTick(Dt);
				T += Dt;
				if (D.Alpha >= 1.f) Open = T;
				if (D.Alpha > 0.f && (I % Every == 0 || Open > 0)) Poses += (Poses.size() > 1 ? "," : "") + Leaves(Me);
			}
			P.SetActorLocation(D.GetActorTransform().TransformPosition(FVector(0, Side * (D.TriggerRadius + 400.0), Half + 3)));
			for (T = 0; T < 4 && Shut < 0;) { GWorld->ShimTick(Dt); T += Dt; if (D.Alpha <= 0.f) Shut = T; }
			S += (Side == 1 ? "[" : ",[") + std::to_string(Side) + "," + std::to_string(Open) + "," + std::to_string(Shut) + "," + Poses + "]]";
		}
		S += "]";
	}
	P.Movement->SetMovementMode(MOVE_Walking);
	return S + "]";
}
/** The player walks straight through every door, there and back: how far of the way (0..1) it came each time. */
static std::string PassDoors(FArgs A)
{
	const float Dt = (float)Num(A, "dt", 1.0 / 30);
	const double From = Num(A, "from", 110);
	ADAStudentCharacter& P = Player();
	const double Half = P.Capsule->HalfHeight;
	std::string S = "[";
	for (const auto& V : List(A, "ids"))
	{
		ADADoor& D = *CastChecked<ADADoor>(GObjects.at((int)V->AsNumber()));
		const FTransform X = D.GetActorTransform();
		const double Aside = Num(A, "aside", 0) * D.Width;
		S += S.size() > 1 ? ",[" : "[";
		for (const int Side : { 1, -1 })
		{
			FHitResult Hit;
			FVector At = X.TransformPosition(FVector(Aside, Side * From, 0));
			const bool bFloor = GWorld->Ray(Hit, At + FVector(0, 0, 60), At - FVector(0, 0, 90), 2);
			if (bFloor) At = Hit.ImpactPoint;
			const FVector Dir = X.TransformVectorNoScale(FVector(0, -Side, 0));
			P.SetActorLocation(At + FVector(0, 0, Half + 3));
			P.Movement->StopMovementImmediately();
			P.Movement->SetMovementMode(MOVE_Walking);
			double Came = 0, T = 0;
			for (; T < 2 * From / 200 + 1 && Came < 2 * From; T += Dt)
			{
				P.AddMovementInput(Dir, 1.f);
				GWorld->ShimTick(Dt);
				Came = (P.GetActorLocation() - At) | Dir;
				if (P.GetActorLocation().Z < At.Z - 300) break;
			}
			S += (Side == 1 ? "[" : ",[") + std::string(bFloor ? "1" : "0") + "," + std::to_string(Came / (2 * From)) + "," + std::to_string(P.GetActorLocation().Z - Half - At.Z) + "]";
		}
		S += "]";
	}
	return S + "]";
}
// -- the manager and the water
static std::string Manager(FArgs A)
{
	ADAIslandManager& M = The<ADAIslandManager>(A);
	const std::string Do = Str(A, "call");
	auto Numbers = [&](const char* K) { TArray<float> V; for (const auto& X : List(A, K)) V.Add((float)X->AsNumber()); return V; };
	if (Do == "clear_water_data") M.ClearWaterData();
	else if (Do == "set_wave_set") M.SetWaveSet(Flag(A, "lake"), Numbers("numbers"));
	else if (Do == "set_wave_mask_base64") { if (!M.SetWaveMaskBase64(Str(A, "data").c_str(), (int32)Num(A, "size"), FVector2D(Vec(A, "min")), FVector2D(Vec(A, "max")))) throw std::string("the wave mask was refused"); }
	else if (Do == "add_river") M.AddRiver(Str(A, "name").c_str(), Numbers("numbers"));
	else if (Do == "refresh_water_caches") M.RefreshWaterCaches();
	else if (Do == "set_hour") M.SetHour((float)Num(A, "hour"));
	else throw "ADAIslandManager: " + Do;
	return "true";
}
static std::string Water(FArgs A)
{
	const ADAIslandManager* M = Island().GetManager();
	std::string S = "[";
	for (const auto& P : List(A, "points"))
	{
		const auto& Q = P->AsArray();
		const FDAWaterInfo W = M->QueryWater(FVector(Q[0]->AsNumber(), Q[1]->AsNumber(), Q[2]->AsNumber()), Flag(A, "waves", true));
		S += (S.size() > 1 ? "," : "") + ShimNumbers({ (double)(int)W.Body, W.StillZ, W.SurfaceZ, W.Normal.X, W.Normal.Y, W.Normal.Z, W.bWaves ? 1.0 : 0.0 });
	}
	return S + "]";
}
static std::string Light(FArgs A)
{
	const ALight& L = The<ALight>(A);
	return "{\"visible\": " + std::string(L.Light->IsVisible() ? "true" : "false") + ", \"intensity\": " + std::to_string(L.Light->Intensity) + ", \"forward\": " + Out(L.Light->GetForwardVector()) + "}";
}
/** At each hour: which of the lights are on, and where the sun and the moon shine to. */
static std::string Hours(FArgs A)
{
	ADAIslandManager& M = The<ADAIslandManager>(A);
	std::string S = "[";
	for (const auto& H : List(A, "hours"))
	{
		M.SetHour((float)H->AsNumber());
		GWorld->ShimTick(0.05f);
		std::string On;
		for (const auto& V : List(A, "lights")) { const ALight* L = CastChecked<ALight>(GObjects.at((int)V->AsNumber())); On += L->Light->IsVisible() && !L->bHidden && L->Light->Intensity > 0 ? '1' : '0'; }
		S += (S.size() > 1 ? ",{" : "{") + std::string("\"on\": \"") + On + "\"";
		for (const auto& [Name, L] : { std::pair<const char*, ALight*>{ "sun", Cast<ALight>(M.Sun.Get()) }, { "moon", Cast<ALight>(M.Moon.Get()) } })
			if (L) S += std::string(", \"") + Name + "\": [" + Out(L->Light->GetForwardVector()) + "," + std::to_string(L->Light->IsVisible() ? L->Light->Intensity : 0.f) + "]";
		S += "}";
	}
	return S + "]";
}
static std::string Beam(FArgs A)
{
	const ADALighthouseBeam& B = The<ADALighthouseBeam>(A);
	std::string S = "[";
	for (const auto& [Spot, Cone] : { std::pair<USpotLightComponent*, UStaticMeshComponent*>{ B.SpotA, B.BeamA }, { B.SpotB, B.BeamB } })
		S += (S.size() > 1 ? ",{" : "{") + std::string("\"intensity\": ") + std::to_string(Spot->Intensity) + ", \"at\": " + Out(Spot->GetComponentLocation()) + ", \"along\": " + Out(Spot->GetForwardVector())
			+ ", \"visible\": " + (Cone->IsVisible() ? "true" : "false") + ", \"apex\": " + Out(Cone->GetComponentTransform().TransformPosition(FVector(0, 0, 50)))
			+ ", \"base\": " + Out(Cone->GetComponentTransform().TransformPosition(FVector(0, 0, -50))) + "}";
	return S + "]";
}
static std::string Hull(FArgs A)
{
	const FTransform X = The<ADAFloatingActor>(A).Mesh->GetComponentTransform();
	return "[" + Out(X.T) + "," + Out(X.Q.GetAxisX() * X.S.X) + "," + Out(X.Q.GetAxisY() * X.S.Y) + "," + Out(X.Q.GetAxisZ() * X.S.Z) + "]";
}
static std::string Birds(FArgs A)
{
	ADABirdFlock& F = The<ADABirdFlock>(A);
	std::string S = "[";
	for (int32 I = 0; I < F.Bodies->GetInstanceCount(); ++I) { FTransform X; F.Bodies->GetInstanceTransform(I, X, true); S += (S.size() > 1 ? "," : "") + Out(X.T); }
	return S + "]";
}
static std::string Audio(FArgs A)
{
	const ADAAmbientSound& S = The<ADAAmbientSound>(A);
	return "{\"playing\": " + std::string(S.Audio->IsPlaying() ? "true" : "false") + ", \"volume\": " + std::to_string(S.Audio->Volume) + ", \"falloff\": " + std::to_string(S.Audio->AttenuationOverrides.FalloffDistance) + "}";
}
// -- people, places, music
static std::string Schedule(FArgs A)
{
	ADANpcDirector& D = The<ADANpcDirector>(A);
	D.SetActiveEvent(Str(A, "event").c_str());
	D.ApplySchedule(Str(A, "schedule").c_str(), Str(A, "weekday").c_str(), Str(A, "period").c_str());
	std::string S = "{";
	TArray<FString> Ids;
	D.SpawnPoints.GetKeys(Ids);
	for (const FString& Id : Ids) if (ADANpcSpawnPoint* P = D.FindSpawnPoint(Id); P && IsValid(P->GetSpawnedNpc())) S += (S.size() > 1 ? "," : "") + ShimQuote(*Id) + ": " + std::to_string(NumberOf(P->GetSpawnedNpc()));
	return S + "}";
}
static std::string Focus(FArgs) { Player().UpdateFocus(); return std::to_string(NumberOf(Player().GetFocusedInteractable())); }
/** Can the player use each of these: of the places around it where a student can stand, [how many there are, at how many it
 *  is what the interact key would take, at how many of those nothing is between the eyes and it, one of the last]. */
static std::string Reach(FArgs A)
{
	ADAStudentCharacter& P = Player();
	const double Half = P.Capsule->HalfHeight, R = P.Capsule->Radius;
	P.bEnableCollision = false;                                      // (or the first portal it is put into takes it away)
	std::string S = "[";
	for (const auto& V : List(A, "ids"))
	{
		AActor* O = CastChecked<AActor>(GObjects.at((int)V->AsNumber()));
		const IDAInteractableInterface* I = CastChecked<IDAInteractableInterface>(O);
		const FVector At = I->GetInteractLocation();
		int Stand = 0, Focused = 0, Seen = 0;
		FVector Good;
		for (const double Far : { 0.3, 0.55, 0.8 }) for (int K = 0; K < 12; ++K)
		{
			const double Turn = K * 3.14159265 / 6, D = std::max(60.0, Far * I->GetInteractRadius());
			FHitResult Hit;
			const FVector Top = At + FVector(D * std::cos(Turn), D * std::sin(Turn), 60);
			if (!GWorld->Ray(Hit, Top, Top - FVector(0, 0, 360), 2) || Hit.FaceIndex == -2 || Hit.ImpactNormal.Z < P.Movement->WalkableFloorZ) continue;
			const FVector C = Hit.ImpactPoint + FVector(0, 0, Half + 3);
			double Distance;
			FVector On, Surface;
			int32 Item;
			if (GWorld->Nearest(C + FVector(0, 0, P.Movement->MaxStepHeight / 2), Half - P.Movement->MaxStepHeight / 2 - R, R, 2, Distance, On, Surface, Item)) continue;
			if (GWorld->Ray(Hit, C, C + FVector(0, 0, Half), 2)) continue;
			++Stand;
			P.SetActorLocationAndRotation(C, FRotator(0, (At - C).Rotation().Yaw, 0));
			P.UpdateFocus();
			if (P.GetFocusedInteractable() != O) continue;
			++Focused;
			const FVector Eye = C + FVector(0, 0, 64);
			if (GWorld->Ray(Hit, Eye, At, 8) && (Hit.ImpactPoint - At).Size() > Num(A, "own", 70)) continue;
			if (!Seen++) Good = C;
		}
		S += (S.size() > 1 ? ",[" : "[") + std::to_string(Stand) + "," + std::to_string(Focused) + "," + std::to_string(Seen) + "," + Out(Good) + "]";
	}
	P.bEnableCollision = true;
	return S + "]";
}
static std::string Interactables(FArgs)
{
	std::string S = "[";
	for (const auto& W : Island().GetInteractables()) if (AActor* A = W.Get()) if (const IDAInteractableInterface* I = Cast<IDAInteractableInterface>(A))
		S += (S.size() > 1 ? "," : "") + std::string("{\"id\": ") + std::to_string(NumberOf(A)) + ", \"name\": " + ShimQuote(*I->GetInteractName()) + ", \"prompt\": " + ShimQuote(*I->GetInteractPrompt())
			+ ", \"at\": " + Out(I->GetInteractLocation()) + ", \"radius\": " + std::to_string(I->GetInteractRadius()) + ", \"class\": " + ShimQuote(*A->GetClass()->GetName()) + "}";
	return S + "]";
}
static std::string Zone(FArgs) { const ADALocationVolume* Z = Island().GetCurrentZone(); return Z ? ShimQuote(*Z->LocationId) : "null"; }
static std::string Travel(FArgs A) { Player().FastTravelTo(&The<ADALocationVolume>(A)); return "true"; }
static std::string Ride(FArgs A) { return Player().SetRiding(Flag(A, "on", true)) ? "true" : "false"; }
static std::string Message(FArgs) { const FDAMessage* M = Island().GetActiveMessage(); return M ? "[" + ShimQuote(*M->Title) + "," + ShimQuote(*M->Body) + "]" : "null"; }
static std::string Music(FArgs A)
{
	UDAMusicSubsystem* M = GWorld->GetSubsystem<UDAMusicSubsystem>();
	if (const std::string Cue = Str(A, "cue"); !Cue.empty()) return M->PlayCue(Cue.c_str()) ? "true" : "false";
	if (Flag(A, "auto")) M->SetAutoMode(0.f);
	return ShimQuote(*M->GetCurrentTrack());
}
static std::string Track(FArgs A) { return ShimQuote(*GWorld->GetSubsystem<UDAMusicSubsystem>()->ResolveZoneTrack(Str(A, "zone").c_str())); }
static std::string Asked(FArgs) { std::string S = "["; for (const std::string& P : ShimAsked()) S += (S.size() > 1 ? "," : "") + ShimQuote(P); return S + "]"; }
static std::string Sounds(FArgs) { std::string S = "["; for (const auto& P : ShimSounds()) S += (S.size() > 1 ? "," : "") + ShimQuote(P.first); ShimSounds().clear(); return S + "]"; }

static std::string Console(FArgs A)
{
	auto It = ShimConsole().find(Str(A, "command"));
	if (It == ShimConsole().end()) throw "no console command " + Str(A, "command");
	TArray<FString> Args;
	for (const auto& V : List(A, "args")) Args.Add(V->AsString());
	It->second.Execute(Args, GWorld);
	return "true";
}

static std::string Assets(FArgs A)
{
	FPaths::Content() = Str(A, "content").c_str();
	const TSharedPtr<FJsonObject>* M = nullptr;
	if (A.TryGetObjectField("meshes", M)) for (const auto& [Name, V] : (*M)->Values)
	{
		const auto& B = V->AsArray();
		GKernel.Meshes[*Name] = FBox(FVector(B[0]->AsNumber(), B[1]->AsNumber(), B[2]->AsNumber()), FVector(B[3]->AsNumber(), B[4]->AsNumber(), B[5]->AsNumber()));
	}
	if (A.TryGetObjectField("sounds", M)) for (const auto& [Name, V] : (*M)->Values) GKernel.Sounds[*Name] = (float)V->AsNumber();
	return "true";
}

/** The work asked of the engine since this was last called, and the time the game's own code took for it. */
extern bool GShimSight;
static std::string Work(FArgs A)
{
	GShimSight = Flag(A, "sight", GShimSight);
	const FShimWork W = GWork;
	GWork = FShimWork();
	std::string S = "{";
	const std::pair<const char*, long long> Rows[] = { { "actor_ticks", W.ActorTicks }, { "component_ticks", W.ComponentTicks }, { "rays", W.Rays }, { "sweeps", W.Sweeps }, { "overlaps", W.Overlaps },
		{ "moves", W.Moves }, { "sun_turns", W.SunTurns }, { "light_changes", W.LightChanges }, { "instance_uploads", W.InstanceUploads }, { "material_writes", W.MaterialWrites } };
	for (const auto& [K, V] : Rows) S += (S.size() > 1 ? ",\"" : "\"") + std::string(K) + "\":" + std::to_string(V);
	return S + "}";
}

static const std::map<std::string, std::string (*)(FArgs)> Commands = {
	{ "assets", Assets }, { "world", World }, { "begin", Begin }, { "player", MakePlayer }, { "tick", Tick }, { "watch", Watch }, { "read", Read }, { "write", Write },
	{ "spawn", [](FArgs A) { return std::to_string(NumberOf(Spawn(A))); } }, { "destroy", [](FArgs A) { return std::string(The<AActor>(A).Destroy() ? "true" : "false"); } },
	{ "place", Place }, { "input", Input }, { "walk", Walk }, { "camera", Camera }, { "log", Log }, { "all", All }, { "query", Query }, { "transform", Transform }, { "leaves", Leaves }, { "try_doors", TryDoors }, { "pass_doors", PassDoors },
	{ "manager", Manager }, { "water", Water }, { "light", Light }, { "beam", Beam }, { "hours", Hours }, { "hull", Hull }, { "birds", Birds }, { "audio", Audio }, { "schedule", Schedule }, { "focus", Focus }, { "reach", Reach },
	{ "interactables", Interactables }, { "zone", Zone }, { "travel", Travel }, { "ride", Ride }, { "message", Message }, { "music", Music }, { "track", Track }, { "asked", Asked }, { "console", Console }, { "sounds", Sounds }, { "work", Work },
};

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C" __attribute__((visibility("default")))
#endif
EXPORT void game_geometry(void* Scene, void* Rays, void* Closest)
{
	GKernel.Scene = Scene;
	GKernel.Rays = (decltype(GKernel.Rays))Rays;
	GKernel.Closest = (decltype(GKernel.Closest))Closest;
}
/** Runs a list of commands and answers with the list of their results; a failure is {"error": why} and ends the list. */
EXPORT const char* game_call(const char* Json)
{
	static const bool bReady = []
	{
		ShimRegister();
		for (UClass* C : { ADirectionalLight::StaticClass(), APointLight::StaticClass(), ASpotLight::StaticClass(), ASkyLight::StaticClass(), AExponentialHeightFog::StaticClass(),
			ASkyAtmosphere::StaticClass(), APlayerStart::StaticClass() }) C->GetName();
		return true;
	}();
	(void)bReady;
	TArray<TSharedPtr<FJsonValue>> Wanted;
	GAnswer = "[";
	auto Add = [](const std::string& S) { GAnswer += (GAnswer.size() > 1 ? "," : "") + S; };
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(FString(Json)), Wanted)) Add("{\"error\": \"no JSON\"}");
	for (const auto& V : Wanted)
	{
		try
		{
			const TSharedPtr<FJsonObject> A = V->AsObject();
			auto It = Commands.find(Str(*A, "do"));
			if (It == Commands.end()) throw "no command " + Str(*A, "do");
			Add(It->second(*A));
		}
		catch (const std::string& Why) { Add("{\"error\": " + ShimQuote(Why) + "}"); break; }
		catch (const std::exception& E) { Add("{\"error\": " + ShimQuote(E.what()) + "}"); break; }
	}
	GAnswer += "]";
	return GAnswer.c_str();
}
