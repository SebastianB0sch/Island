// A tiny stand-in for the part of the engine that UDAAvatarComponent and UDAAvatarAnimInstance use: enough to compile
// both files unmodified and to play takes through them (Tools/tests/playback/playback.cpp). Not a replacement for a
// real build: signatures are the engine's as far as these files use them, behaviour is reduced to transforms and poses.
#pragma once
#include "ue_mock.h"
#include <cstdarg>
#include <cstdio>
#include <initializer_list>
#include <memory>

typedef int8_t int8; typedef uint32_t uint32;
#define PI (3.1415926535897932f)
#define DUELACADEMYISLAND_API
#define UCLASS(...)
#define USTRUCT(...)
#define UENUM(...)
#define UPROPERTY(...)
#define UFUNCTION(...)
#define UMETA(...)
#define UE_LOG(...) UeLog(__VA_ARGS__)
#define SCENE_QUERY_STAT(x) FName(#x)
enum ELog { LogTemp, Log, Warning };
template <class... A> void UeLog(ELog, ELog, const char*, A...) {}
struct FMathExtra : FMath {
  static bool IsFinite(float x) { return std::isfinite(x); }
  static float Fmod(float a, float b) { return std::fmod(a, b); }
  static float Atan(float x) { return std::atan(x); }
  static float FInterpTo(float c, float t, float dt, float s) { if (s <= 0) return t; float d = t - c; return d * d < 1e-8f ? t : c + d * Clamp(dt * s, 0.f, 1.f); }
  static float FInterpConstantTo(float c, float t, float dt, float s) { return c + Clamp(t - c, -s * dt, s * dt); }
  static float FindDeltaAngleDegrees(float a, float b) { float d = std::fmod(b - a, 360.f); return d > 180 ? d - 360 : (d < -180 ? d + 360 : d); }
  template <class V> static float GetMappedRangeValueClamped(const V& i, const V& o, float x) { return Lerp(o.X, o.Y, Clamp((x - i.X) / (i.Y - i.X), 0.f, 1.f)); }
  // (rotations about the vertical only: all a character on foot has)
  template <class R> static R RInterpTo(const R& c, const R& t, float dt, float s) { const float d = FindDeltaAngleDegrees((float)c.Yaw, (float)t.Yaw); return R(0, c.Yaw + d * Clamp(dt * s, 0.f, 1.f), 0); }
  template <class R> static R RInterpConstantTo(const R& c, const R& t, float dt, float s) { const float d = FindDeltaAngleDegrees((float)c.Yaw, (float)t.Yaw); return R(0, c.Yaw + Clamp(d, -s * dt, s * dt), 0); }
  static std::mt19937& G() { static std::mt19937 g(7); return g; }
  static float FRand() { return std::uniform_real_distribution<float>(0, 1)(G()); }
  static float FRandRange(float a, float b) { return a + (b - a) * FRand(); }
};
#define FMath FMathExtra

// ---- names, strings, containers
struct UObject; struct UClass {};
template <class T> struct TObjectPtr {
  T* P = nullptr;
  TObjectPtr() {}
  TObjectPtr(T* p) : P(p) {}
  T* Get() const { return P; }
  T* operator->() const { return P; }
  T& operator*() const { return *P; }
  operator T*() const { return P; }
};
template <class K, class V> struct TMap {
  std::vector<TPair<K, V>> D;
  V* Find(const K& k) { for (auto& p : D) if (p.Key == k) return &p.Value; return nullptr; }
  const V* Find(const K& k) const { return const_cast<TMap*>(this)->Find(k); }
  V FindRef(const K& k) const { const V* v = Find(k); return v ? *v : V(); }
  V& FindOrAdd(const K& k) { if (V* v = Find(k)) return *v; D.push_back(TPair<K, V>(k, V())); return D.back().Value; }
  void Add(const K& k, const V& v) { FindOrAdd(k) = v; }
  bool Contains(const K& k) const { return Find(k) != nullptr; }
  void Reset() { D.clear(); }
  auto begin() { return D.begin(); }
  auto end() { return D.end(); }
};
template <class T> struct TArrayView { TArrayView(T* p, int32 n) : P(p), N(n) {} T* P; int32 N; T& operator[](int32 i) const { return P[i]; } int32 Num() const { return N; } };

struct FRotator {
  double Pitch = 0, Yaw = 0, Roll = 0;
  FRotator() {}
  FRotator(double p, double y, double r) : Pitch(p), Yaw(y), Roll(r) {}
  FQuat Quaternion() const {
    const double k = 3.14159265358979 / 360, SP = std::sin(Pitch * k), CP = std::cos(Pitch * k), SY = std::sin(Yaw * k), CY = std::cos(Yaw * k), SR = std::sin(Roll * k), CR = std::cos(Roll * k);
    return {CR * SP * SY - SR * CP * CY, -CR * SP * CY - SR * CP * SY, CR * CP * SY - SR * SP * CY, CR * CP * CY + SR * SP * SY};
  }
  FVector RotateVector(const FVector& v) const { return Quaternion().RotateVector(v); }
};
inline FRotator FVector::Rotation() const { return FRotator(std::atan2(Z, Size2D()) * 57.29577951308232, std::atan2(Y, X) * 57.29577951308232, 0); }
struct FVector2f { float X, Y; FVector2f(float x, float y) : X(x), Y(y) {} };
struct FLinearColor { float R = 0, G = 0, B = 0, A = 1; FLinearColor() {} FLinearColor(float r, float g, float b, float a = 1) : R(r), G(g), B(b), A(a) {} };

// ---- objects, actors, components
struct UWorld; struct AActor; struct APawn; struct USkeletalMeshComponent;
struct UObject { virtual ~UObject() {} FString GetName() const { return "Object"; } FName GetFName() const { return FName(Tag); } UObject* GetOuter() const { return Outer; } UObject* Outer = nullptr; std::string Tag = "Object"; };
template <class T, class U> T* Cast(U* o) { return dynamic_cast<T*>(const_cast<std::remove_const_t<U>*>(o)); }
template <class T, class U> T* Cast(const TObjectPtr<U>& o) { return dynamic_cast<T*>(o.Get()); }
enum { RF_Transient, LOAD_NoWarn = 1, LOAD_Quiet = 2 };
inline std::map<std::string, UObject*>& Assets() { static std::map<std::string, UObject*> A; return A; }
template <class T> T* LoadObject(UObject*, const TCHAR* Name, const TCHAR* = nullptr, uint32 = 0) {
  std::string n(Name); n = n.substr(n.rfind('.') + 1); auto i = Assets().find(n); return i == Assets().end() ? nullptr : dynamic_cast<T*>(i->second);
}
struct AActor : UObject { FTransform Where; FVector Velocity; UWorld* World = nullptr; FVector GetVelocity() const { return Velocity; }
  FRotator GetActorRotation() const { FVector f = Where.R.RotateVector(FVector(1, 0, 0)); return FRotator(0, std::atan2(f.Y, f.X) * 57.29577951, 0); } };
struct APawn : AActor { bool bPlayer = true; bool IsPlayerControlled() const { return bPlayer; } };
struct FHitResult { bool bStartPenetrating = false; FVector ImpactPoint, ImpactNormal = FVector(0, 0, 1); };
struct FFindFloorResult { bool bBlockingHit = false; FHitResult HitResult; };
// Walking on the ground as UCharacterMovementComponent does it (CalcVelocity, ApplyVelocityBraking, PhysicsRotation of
// UE 5.8, reduced to one flat step a frame); the defaults are the engine's.
struct UCharacterMovementComponent {
  bool bFalling = false; FFindFloorResult CurrentFloor; bool IsFalling() const { return bFalling; } bool IsMovingOnGround() const { return !bFalling; } float GetGravityZ() const { return -980.f; }
  FVector Velocity; FRotator RotationRate = FRotator(0, 360, 0);
  float MaxWalkSpeed = 600, MinAnalogWalkSpeed = 0, MaxAcceleration = 2048, BrakingDecelerationWalking = 2048, GroundFriction = 8, BrakingFriction = 0, BrakingFrictionFactor = 2;
  bool bUseSeparateBrakingFriction = false, bOrientRotationToMovement = false;
  void Brake(float Dt) {
    const double F = std::max(0.f, (bUseSeparateBrakingFriction ? BrakingFriction : GroundFriction) * BrakingFrictionFactor); const FVector Old = Velocity, Rev = Old.GetSafeNormal() * -BrakingDecelerationWalking;
    for (double Left = Dt; Left > 1e-6;) { const double S = Left > 1 / 33.0 ? std::min(1 / 33.0, Left * 0.5) : Left; Left -= S; Velocity = Velocity + (Velocity * -F + Rev) * S; if (FVector::DotProduct(Velocity, Old) <= 0) { Velocity = FVector(); return; } }
    if (Velocity.Size() <= 10) Velocity = FVector();
  }
  void Walk(const FVector& Input, float Dt) {
    const double Stick = std::min(1.0, Input.Size()); const FVector Dir = Input.GetSafeNormal(), Accel = Dir * (MaxAcceleration * Stick); const bool None = Stick < 1e-4;
    const double Max = std::max(MaxWalkSpeed * Stick, (double)MinAnalogWalkSpeed); auto Over = [&](double M) { return Velocity.SizeSquared() > M * M * 1.01; };
    if (None || Over(Max)) { const bool Was = Over(Max); const FVector Old = Velocity; Brake(Dt); if (Was && Velocity.Size() < Max && FVector::DotProduct(Accel, Old) > 0) Velocity = Old.GetSafeNormal() * Max; }
    else { const double Speed = Velocity.Size(); Velocity = Velocity - (Velocity - Dir * Speed) * std::min(Dt * GroundFriction, 1.f); }
    if (!None) { const double M = Over(Max) ? Velocity.Size() : Max; Velocity += Accel * Dt; if (Velocity.Size() > M) Velocity = Velocity.GetSafeNormal() * M; }
  }
};
struct ACharacter : APawn { UCharacterMovementComponent Move; UCharacterMovementComponent* GetCharacterMovement() const { return const_cast<UCharacterMovementComponent*>(&Move); } };
// a character on foot: the input of a frame is consumed by the movement, which ticks before its pawn
struct AFootPawn : ACharacter {
  FVector Pending, Last;
  void AddMovementInput(const FVector& Dir, float Scale) { Pending += Dir * Scale; }
  FVector GetLastMovementInputVector() const { return Last; }
  void SetActorRotation(const FRotator& r) { Where.R = r.Quaternion(); }
  void Step(float Dt) {
    Last = Pending; Pending = FVector(); Move.Walk(Last, Dt);
    if (Move.bOrientRotationToMovement && Last.Size() > 1e-4) { const float D = FMath::FindDeltaAngleDegrees((float)GetActorRotation().Yaw, (float)Last.Rotation().Yaw), M = (float)Move.RotationRate.Yaw * Dt; SetActorRotation(FRotator(0, GetActorRotation().Yaw + FMath::Clamp(D, -M, M), 0)); }
    Where.T += Move.Velocity * Dt; Velocity = Move.Velocity;
  }
};
struct APlayerCameraManager { FVector L; FVector GetCameraLocation() const { return L; } };
struct APlayerController : AActor { APlayerCameraManager* PlayerCameraManager = nullptr; };
struct FCollisionQueryParams { FCollisionQueryParams(FName, bool, const AActor* = nullptr) {} };
enum ECollisionChannel { ECC_Visibility };
struct UWorld {
  std::function<bool(const FVector&, double&, FVector&)> Ground;   // height and normal under a point
  bool LineTraceSingleByChannel(FHitResult& H, const FVector& A, const FVector& B, ECollisionChannel, const FCollisionQueryParams&) const {
    double z; FVector n; if (!Ground || !Ground(A, z, n) || z > A.Z || z < B.Z) return false;
    H.ImpactPoint = FVector(A.X, A.Y, z); H.ImpactNormal = n; return true;
  }
  APlayerController* GetFirstPlayerController() const { return nullptr; }
};
enum ELevelTick { LEVELTICK_All };
struct FActorComponentTickFunction {};
struct UActorComponent : UObject {
  struct { bool bCanEverTick, bStartWithTickEnabled; } PrimaryComponentTick;
  AActor* Owner = nullptr;
  AActor* GetOwner() const { return Owner; }
  virtual void BeginPlay() {}
  virtual void TickComponent(float, ELevelTick, FActorComponentTickFunction*) {}
  void RegisterComponent() {}
  void SetComponentTickEnabled(bool) {}
};
namespace ECollisionEnabled { enum Type { NoCollision }; }
struct USceneComponent : UActorComponent {
  FTransform Rel; USceneComponent* Parent = nullptr;
  void SetupAttachment(USceneComponent* p) { Parent = p; }
  USceneComponent* GetAttachParent() const { return Parent; }
  FTransform GetComponentTransform() const { return Parent ? Rel * Parent->GetComponentTransform() : (Owner ? Rel * Owner->Where : Rel); }
  FVector GetComponentLocation() const { return GetComponentTransform().T; }
  FVector GetComponentScale() const { return GetComponentTransform().S; }
  FVector GetRelativeLocation() const { return Rel.T; }
  void SetRelativeLocation(const FVector& t) { Rel.T = t; }
  void SetRelativeRotation(const FRotator& r) { Rel.R = r.Quaternion(); }
  void SetRelativeRotation(const FQuat& r) { Rel.R = r; }
  void SetRelativeScale3D(const FVector& s) { Rel.S = s; }
  void SetCollisionEnabled(ECollisionEnabled::Type) {}
  void SetCullDistance(float) {} void SetCastShadow(bool) {}
  void SetGenerateOverlapEvents(bool) {}
  void SetCanEverAffectNavigation(bool) {}
  bool WasRecentlyRendered(float) const { return true; }
};
struct UMaterialInstanceDynamic : UObject { void SetVectorParameterValue(FName, const FLinearColor&) {} };
struct UStaticMesh : UObject {};
struct UStaticMeshComponent : USceneComponent {
  bool bCastDynamicShadow, CastShadow; UStaticMesh* M = nullptr;
  void SetStaticMesh(UStaticMesh* m) { M = m; } UStaticMesh* GetStaticMesh() const { return M; }
  int32 GetMaterialIndex(FName) const { return INDEX_NONE; } UMaterialInstanceDynamic* CreateDynamicMaterialInstance(int32) { return nullptr; }
};
struct UMorphTarget {};
struct FBoxSphereBounds { FVector Origin, BoxExtent; };
struct USkeletalMesh : UObject {
  FReferenceSkeleton Ref; std::vector<std::string> Morphs;
  const FReferenceSkeleton& GetRefSkeleton() const { return Ref; }
  FBoxSphereBounds GetImportedBounds() const { return {FVector(0, 0, 85), FVector(30, 20, 85)}; }
  UMorphTarget* FindMorphTarget(FName n) const { static UMorphTarget T; for (auto& m : Morphs) if (m == n.n) return &T; return nullptr; }
};
template <class T> T* NewObject(UObject* Outer, FName = NAME_None, int = 0) { T* o = new T; o->Outer = Outer; o->Owner = dynamic_cast<AActor*>(Outer); return o; }

// ---- animation
struct FMeshPoseBoneIndex { int32 i; explicit FMeshPoseBoneIndex(int32 x) : i(x) {} };
struct FBoneContainer {
  const FReferenceSkeleton* Ref = nullptr; bool IsValid() const { return Ref != nullptr; }
  const FReferenceSkeleton& GetReferenceSkeleton() const { return *Ref; }
  FCompactPoseBoneIndex MakeCompactPoseIndex(FMeshPoseBoneIndex m) const { return FCompactPoseBoneIndex(m.i); }
};
struct FBlendedCurve {};
namespace UE { namespace Anim { struct FStackAttributeContainer {}; } }
struct UAnimInstance;
struct FAnimInstanceProxy;
struct FPoseContext {
  FCompactPose Pose; FBlendedCurve Curve; UE::Anim::FStackAttributeContainer CustomAttributes; const FReferenceSkeleton* Ref;
  FPoseContext(FAnimInstanceProxy* P);
  void ResetToRefPose() { Pose.L.assign(Ref->Ref.begin(), Ref->Ref.end()); Pose.Parent = Ref->Parents; }
};
struct FAnimationPoseData { FPoseContext& C; FAnimationPoseData(FPoseContext& c) : C(c) {} };
struct FAnimationInitializeContext { FAnimationInitializeContext(FAnimInstanceProxy*) {} };
struct FAnimationCacheBonesContext { FAnimationCacheBonesContext(FAnimInstanceProxy*) {} };
struct FAnimationUpdateContext {};
struct FPackedTransform { float X, Y, Z, W, TX, TY, TZ; FTransform Get() const { return FTransform(FQuat(X, Y, Z, W), FVector(TX, TY, TZ)); } };
struct UAnimSequence : UObject {
  const FPackedTransform* F = nullptr; int Frames = 0, Bones = 0; double Fps = 30;      // (left as they are in the file: a scene samples a few of them)
  float GetPlayLength() const { return (float)((Frames - 1) / Fps); }
  void Sample(double t, FCompactPose& P) const {
    const double x = std::min(std::max(t * Fps, 0.0), (double)Frames - 1); const int i = std::min((int)x, Frames - 2); const double u = x - i;
    P.L.resize(Bones);
    for (int b = 0; b < Bones; ++b) { const FTransform A = F[(size_t)i * Bones + b].Get(), B = F[(size_t)(i + 1) * Bones + b].Get(); P.L[b] = FTransform(FQuat::Slerp(A.R, B.R, u), FMath::Lerp(A.T, B.T, u)); }
  }
};
struct FAnimNode_SequencePlayer_Standalone {
  UAnimSequence* S = nullptr; float T = 0;
  void Initialize_AnyThread(const FAnimationInitializeContext&) {} void CacheBones_AnyThread(const FAnimationCacheBonesContext&) {} void Update_AnyThread(const FAnimationUpdateContext&) {}
  UAnimSequence* GetSequence() const { return S; } bool SetSequence(UAnimSequence* s) { S = s; return true; }
  bool SetLoopAnimation(bool) { return true; } bool SetPlayRate(float) { return true; } void SetAccumulatedTime(float t) { T = t; }
  void Evaluate_AnyThread(FPoseContext& O) { if (S) { S->Sample(T, O.Pose); O.Pose.Parent = O.Ref->Parents; } else O.ResetToRefPose(); }
};
struct FAnimInstanceProxy {
  UAnimInstance* Inst; FBoneContainer Bones;
  FAnimInstanceProxy(UAnimInstance* I) : Inst(I) {}
  virtual ~FAnimInstanceProxy() {}
  const FBoneContainer& GetRequiredBones() const { return Bones; }
  virtual void Initialize(UAnimInstance*) {} virtual void CacheBones() {} virtual void UpdateAnimationNode(const FAnimationUpdateContext&) {} virtual bool Evaluate(FPoseContext&) { return false; }
};
inline FPoseContext::FPoseContext(FAnimInstanceProxy* P) : Ref(P->Bones.Ref) {}      // (without a pose until one is evaluated, as in the engine)
struct FAnimationRuntime {
  static FTransform GetComponentSpaceTransformRefPose(const FReferenceSkeleton& R, int32 b) { FTransform t = R.Ref[b]; for (int32 p = R.Parents[b]; p >= 0; p = R.Parents[p]) t = t * R.Ref[p]; return t; }
  static void BlendPosesTogetherIndirect(TArrayView<const FCompactPose* const> P, TArrayView<const FBlendedCurve* const>, TArrayView<const UE::Anim::FStackAttributeContainer* const>, TArrayView<const float> W, FAnimationPoseData& O) {
    auto& L = O.C.Pose.L; L.resize(P[0]->L.size()); O.C.Pose.Parent = P[0]->Parent;
    for (size_t b = 0; b < L.size(); ++b) {
      const FQuat r = P[0]->L[b].R; double q[4] = {0, 0, 0, 0}; FVector t;
      for (int32 i = 0; i < P.Num(); ++i) { const FTransform& f = P[i]->L[b]; const double s = (f.R.X * r.X + f.R.Y * r.Y + f.R.Z * r.Z + f.R.W * r.W < 0 ? -1 : 1) * W[i]; q[0] += s * f.R.X; q[1] += s * f.R.Y; q[2] += s * f.R.Z; q[3] += s * f.R.W; t += f.T * W[i]; }
      L[b] = FTransform(FQuat(q[0], q[1], q[2], q[3]).GetNormalized(), t);
    }
  }
};
struct UAnimInstance : UObject {
  USkeletalMeshComponent* Comp = nullptr; std::unique_ptr<FAnimInstanceProxy> Proxy; std::map<std::string, float> Morph;
  virtual void NativeInitializeAnimation() {} virtual void NativeUpdateAnimation(float) {} virtual FAnimInstanceProxy* CreateAnimInstanceProxy() { return nullptr; }
  USkeletalMeshComponent* GetSkelMeshComponent() const { return Comp; }
  void SetMorphTarget(FName n, float v) { Morph[n.n] = v; }
  AActor* GetOwningActor() const; APawn* TryGetPawnOwner() const { return dynamic_cast<APawn*>(GetOwningActor()); } UWorld* GetWorld() const { return GetOwningActor()->World; }
  template <class T> T& GetProxyOnGameThread() { return static_cast<T&>(*Proxy); }
};
enum class EVisibilityBasedAnimTickOption : uint8 { AlwaysTickPoseAndRefreshBones, OnlyTickPoseWhenRendered };
enum class EAnimationMode { AnimationSingleNode, AnimationBlueprint };
struct USkeletalMeshComponent;
inline UAnimInstance* (*MakeAnimInstance)() = nullptr;
inline USkeletalMeshComponent* LastSkel = nullptr;   // the mesh the avatar made (it is private there)
struct USkeletalMeshComponent : USceneComponent {
  EVisibilityBasedAnimTickOption VisibilityBasedAnimTickOption; bool bEnableUpdateRateOptimizations = false;
  USkeletalMesh* Mesh = nullptr; UAnimInstance* Inst = nullptr; TArray<FTransform> CS;
  void SetSkeletalMeshAsset(USkeletalMesh* m) { Mesh = m; } USkeletalMesh* GetSkeletalMeshAsset() const { return Mesh; }
  void SetAnimationMode(EAnimationMode) {} void SetRenderCustomDepth(bool) {} void SetCustomDepthStencilValue(int32) {}
  TArray<FName> GetMaterialSlotNames() const { return {}; } void ShowMaterialSection(int32, int32, bool, int32) {} UMaterialInstanceDynamic* CreateDynamicMaterialInstance(int32) { return nullptr; }
  void SetLeaderPoseComponent(USkeletalMeshComponent*) {} void PlayAnimation(UAnimSequence*, bool) {} void SetPlayRate(float) {} float GetPlayRate() const { return 1; } float GetPosition() const { return 0; }
  UAnimInstance* GetAnimInstance() const { return Inst; } void InitializeAnimScriptInstance(bool) {}
  void SetAnimInstanceClass(UClass*) { LastSkel = this; Inst = MakeAnimInstance(); Inst->Comp = this; Inst->Proxy.reset(Inst->CreateAnimInstanceProxy()); Inst->Proxy->Bones.Ref = &Mesh->Ref; CS.SetNum(Mesh->Ref.GetNum());
    Inst->Proxy->Initialize(Inst); Inst->Proxy->CacheBones(); Inst->NativeInitializeAnimation(); }
  int32 GetBoneIndex(FName n) const { return Mesh->Ref.FindBoneIndex(n); }
  const TArray<FTransform>& GetComponentSpaceTransforms() const { return CS; }
  FTransform GetBoneTransform(int32 i, const FTransform& W) const { return CS[i] * W; }
  void TickPose(float Dt) {
    Inst->NativeUpdateAnimation(Dt); FAnimationUpdateContext U; Inst->Proxy->UpdateAnimationNode(U); FPoseContext O(Inst->Proxy.get()); Inst->Proxy->Evaluate(O);
    for (int32 b = 0; b < CS.Num(); ++b) CS[b] = Mesh->Ref.Parents[b] < 0 ? O.Pose.L[b] : O.Pose.L[b] * CS[Mesh->Ref.Parents[b]];
  }
};
inline AActor* UAnimInstance::GetOwningActor() const { return Comp->Owner; }
