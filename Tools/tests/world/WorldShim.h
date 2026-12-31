// Unreal as far as the game's world code uses it: objects, actors, components, collision, movement, timers and a tick.
// The game's own .cpp files are compiled unmodified against this header (Tools/worldtest/gamehost.py stages them and writes
// the *.generated.h files the header tool would). Strings, containers, JSON, files and the random stream are the duel
// tests' shim; line traces, sweeps and overlaps are answered by Tools/worldtest/kernel.cpp with the island's geometry.
//
// What is simplified is said where it is: the capsule walk (UCharacterMovementComponent), sweeps (UWorld::Sweep).
#pragma once

// The duel shim's object model is for code that never meets a world. It keeps its names, moved out of the way.
#include "DuelNames.h"
#include "UnrealShim.h"
#undef UObject
#undef UWorld
#undef UClass
#undef UGameInstance
#undef UGameInstanceSubsystem
#undef FSubsystemCollectionBase
#undef UInterface
#undef USaveGame
#undef FVector
#undef FVector2D
#undef FMath
#undef FColor
#undef FLinearColor
#undef TWeakObjectPtr
#undef TObjectPtr
#undef Cast
#undef NewObject
#undef GetTransientPackage
#undef FTickerDelegate
#undef FTSTicker
#undef FCommandLine
#undef FParse
#undef FPaths
#undef FFileHelper
#undef IFileManager
#undef FDateTime
#undef FConsoleCommandWithWorldAndArgsDelegate
#undef FConsoleCommandWithWorldDelegate
#undef FAutoConsoleCommandWithWorldAndArgs
#undef FAutoConsoleCommandWithWorld

#include <map>
#include <set>

#undef GENERATED_BODY
#define SHIM_PASTE2(A, B, C) A##_##B##C
#define SHIM_PASTE(A, B, C) SHIM_PASTE2(A, B, C)
#define GENERATED_BODY(...) SHIM_PASTE(CURRENT_FILE_ID, __LINE__, _GENERATED_BODY)
#define WITH_EDITOR 0
#define WITH_EDITORONLY_DATA 0
#define SCENE_QUERY_STAT(X) 0
#define UE_BUILD_SHIPPING 0
#define RETURN_QUICK_DECLARE_CYCLE_STAT(A, B) return TStatId()
#define STATGROUP_Tickables 0
#define UE_PI PI
#define UE_KINDA_SMALL_NUMBER KINDA_SMALL_NUMBER
#define UE_SMALL_NUMBER SMALL_NUMBER
#define ENGINE_API
#define ensureMsgf(X, ...) (!!(X))
#define verify(X) check(X)
#define LOCTEXT(K, V) FText::FromString(V)
#define NSLOCTEXT(N, K, V) FText::FromString(V)
struct TStatId {};
class UObject;
class UWorld;
class AActor;
class APawn;
class AController;
class APlayerController;
class USceneComponent;
class UPrimitiveComponent;

inline uint64 GFrameCounter = 1;
inline UWorld* GWorld = nullptr;

// ---- log: kept, so that a check can read what the game reported ---------------------------------------------------------
struct FWorldLog
{
	struct FLine { int32 Level; std::string Text; };
	static std::vector<FLine>& Lines() { static std::vector<FLine> L; return L; }
	static void Add(int32 Level, const FString& Text) { Lines().push_back({ Level, *Text }); }
};
#undef UE_LOG
#define UE_LOG(Category, Verbosity, Format, ...) FWorldLog::Add(FShimLog::Verbosity, FString::Printf(Format, ##__VA_ARGS__))

struct FCommandLine
{
	static FString& Line() { static FString L; return L; }
	static const TCHAR* Get() { return *Line(); }
};
struct FParse : DuelFParse
{
	/** Whole words, as in the engine: -DAPortalTest does not answer for -DAPortal. */
	static bool Param(const TCHAR* Line, const TCHAR* Name)
	{
		const std::string L = std::string(" ") + Line + " ", N = std::string(" -") + Name + " ";
		return FString(L).Contains(FString(N));
	}
};

// ---- files --------------------------------------------------------------------------------------------------------------
struct FMemory { static void* Memcpy(void* To, const void* From, size_t N) { return std::memcpy(To, From, N); } static void Memzero(void* To, size_t N) { std::memset(To, 0, N); } };
struct FCrc
{
	static uint32 MemCrc32(const void* Data, int32 Length, uint32 Crc = 0)
	{
		Crc = ~Crc;
		for (int32 I = 0; I < Length; ++I) { Crc ^= ((const uint8*)Data)[I]; for (int B = 0; B < 8; ++B) Crc = Crc >> 1 ^ (0xEDB88320u & (0u - (Crc & 1))); }
		return ~Crc;
	}
	static uint32 StrCrc32(const TCHAR* S, uint32 Crc = 0) { return MemCrc32(S, (int32)std::strlen(S), Crc); }
};
struct FDateTime : DuelFDateTime { static FDateTime UtcNow() { FDateTime D; D.Ticks = 1; return D; } static FDateTime Now() { return UtcNow(); } FString ToIso8601() const { return "2026-01-01T00:00:00.000Z"; } };
/** Saved/ is a folder in memory: every world begins with no save. */
inline std::map<std::string, std::string>& ShimSaved() { static std::map<std::string, std::string> M; return M; }
struct FPaths : DuelFPaths
{
	static bool IsRelative(const FString& P) { return P.IsEmpty() || (*P)[0] != '/'; }
	static FString ProjectSavedDir() { return "/saved/"; }
	static FString ConvertRelativePathToFull(const FString& P) { return P; }
	static FString GetPath(const FString& P) { const size_t D = std::string(*P).rfind('/'); return D == std::string::npos ? FString() : P.Left((int32)D); }
	static bool FileExists(const FString& P) { return ShimSaved().count(*P) || DuelFPaths::FileExists(P); }
};
struct FFileHelper : DuelFFileHelper
{
	static bool LoadFileToArray(TArray<uint8>& Out, const TCHAR* P) { auto It = ShimSaved().find(P); if (It == ShimSaved().end()) return false; Out.Reset(); for (char C : It->second) Out.Add((uint8)C); return true; }
	static bool LoadFileToString(FString& Out, const TCHAR* P) { auto It = ShimSaved().find(P); if (It == ShimSaved().end()) return DuelFFileHelper::LoadFileToString(Out, P); Out = FString(It->second); return true; }
	static bool SaveStringToFile(const FString& In, const TCHAR* P) { ShimSaved()[P] = *In; return true; }
	static bool SaveArrayToFile(const TArray<uint8>& In, const TCHAR* P) { ShimSaved()[P] = std::string((const char*)In.GetData(), In.Num()); return true; }
};
enum { COPY_OK, COPY_Fail };
class IFileManager : public DuelIFileManager
{
public:
	static IFileManager& Get() { static IFileManager M; return M; }
	bool Delete(const TCHAR* P, bool = false, bool = false, bool = false) { return ShimSaved().erase(P) != 0; }
	bool MakeDirectory(const TCHAR*, bool = false) { return true; }
	bool FileExists(const TCHAR* P) const { return FPaths::FileExists(P); }
	int64 FileSize(const TCHAR* P) const { auto It = ShimSaved().find(P); return It == ShimSaved().end() ? -1 : (int64)It->second.size(); }
	uint32 Copy(const TCHAR* To, const TCHAR* From, bool = true, bool = false) { auto It = ShimSaved().find(From); if (It == ShimSaved().end()) return COPY_Fail; const std::string S = It->second; ShimSaved()[To] = S; return COPY_OK; }
	bool Move(const TCHAR* To, const TCHAR* From, bool = true, bool = false) { return Copy(To, From) == COPY_OK && Delete(From); }
};

// ---- mathematics --------------------------------------------------------------------------------------------------------
namespace EAxis { enum Type { None, X, Y, Z }; }
struct FVector2D;
struct FRotator;
struct FQuat;
struct FVector2f { float X = 0, Y = 0; FVector2f() = default; FVector2f(float A, float B) : X(A), Y(B) {} };
struct FVector4 { double X = 0, Y = 0, Z = 0, W = 0; FVector4() = default; FVector4(double A, double B, double C, double D = 1) : X(A), Y(B), Z(C), W(D) {} };
struct FIntPoint { int32 X = 0, Y = 0; FIntPoint() = default; FIntPoint(int32 A, int32 B) : X(A), Y(B) {} };
struct FIntVector { int32 X = 0, Y = 0, Z = 0; FIntVector() = default; FIntVector(int32 A, int32 B, int32 C) : X(A), Y(B), Z(C) {} };
inline uint32 GetTypeHash(const FIntVector& V) { return HashCombine(HashCombine((uint32)V.X * 2654435761u, (uint32)V.Y * 2246822519u), (uint32)V.Z * 3266489917u); }

struct FMath : DuelFMath
{
	static float Sin(float V) { return std::sin(V); }
	static double Sin(double V) { return std::sin(V); }
	static float Cos(float V) { return std::cos(V); }
	static double Cos(double V) { return std::cos(V); }
	static float Acos(float V) { return std::acos(Clamp(V, -1.f, 1.f)); }
	static double Acos(double V) { return std::acos(Clamp(V, -1.0, 1.0)); }
	static float Asin(float V) { return std::asin(Clamp(V, -1.f, 1.f)); }
	static float Tan(float V) { return std::tan(V); }
	static float Atan(float V) { return std::atan(V); }
	template <class A, class B> static auto Atan2(A Y, B X) { using T = std::common_type_t<A, B, float>; return (T)std::atan2((T)Y, (T)X); }
	static float Sqrt(float V) { return std::sqrt(V); }
	static double Sqrt(double V) { return std::sqrt(V); }
	template <class A, class B> static auto Pow(A X, B Y) { using T = std::common_type_t<A, B, float>; return (T)std::pow((T)X, (T)Y); }
	static float Exp(float V) { return std::exp(V); }
	static float Exp2(float V) { return std::exp2(V); }
	static float Loge(float V) { return std::log(V); }
	static float Frac(float V) { return V - std::floor(V); }
	static double Frac(double V) { return V - std::floor(V); }
	static double Fractional(double V) { return V - std::trunc(V); }
	template <class A, class B> static auto Fmod(A X, B Y) { using T = std::common_type_t<A, B, float>; return (T)std::fmod((T)X, (T)Y); }
	static float FloorToFloat(float V) { return std::floor(V); }
	static float RoundToFloat(float V) { return std::floor(V + 0.5f); }
	static int32 RoundToInt32(double V) { return (int32)std::floor(V + 0.5); }
	static int64 RoundToInt64(double V) { return (int64)std::floor(V + 0.5); }
	static int64 FloorToInt64(double V) { return (int64)std::floor(V); }
	static int32 FloorToInt32(double V) { return (int32)std::floor(V); }
	static int32 CeilToInt32(double V) { return (int32)std::ceil(V); }
	template <class T> static T Square(T V) { return V * V; }
	template <class T> static T Sign(T V) { return V > (T)0 ? (T)1 : (V < (T)0 ? (T)-1 : (T)0); }
	template <class T> static T Min3(T A, T B, T C) { return Min(Min(A, B), C); }
	template <class T> static T DegreesToRadians(T V) { return (T)(V * 3.14159265358979323846 / 180.0); }
	template <class T> static T RadiansToDegrees(T V) { return (T)(V * 180.0 / 3.14159265358979323846); }
	static bool IsNearlyZero(double V, double E = 1e-8) { return std::fabs(V) <= E; }
	template <class T, class U, class V> static T SmoothStep(T A, U B, V X) { if (X <= A) return 0; if (X >= B) return 1; const T F = (T)((X - A) / (B - A)); return F * F * (3 - 2 * F); }
	static float FRandRange(float A, float B) { return A + (B - A) * FRand(); }
	static double FRandRange(double A, double B) { return A + (B - A) * FRand(); }
	static int32 Rand() { return std::rand(); }
	template <class A, class B> static float FindDeltaAngleDegrees(A From, B To)
	{
		double D = std::fmod((double)To - (double)From, 360.0);
		if (D > 180.0) D -= 360.0;
		if (D < -180.0) D += 360.0;
		return (float)D;
	}
	static double UnwindDegrees(double A) { A = std::fmod(A, 360.0); return A > 180.0 ? A - 360.0 : (A < -180.0 ? A + 360.0 : A); }
	static float FixedTurn(float Now, float Wish, float Step);
	static float FInterpTo(float Now, float Target, float Delta, float Speed)
	{
		if (Speed <= 0.f) return Target;
		const float D = Target - Now;
		return D * D < 1.e-8f ? Target : Now + D * Clamp(Delta * Speed, 0.f, 1.f);
	}
	static float FInterpConstantTo(float Now, float Target, float Delta, float Speed) { const float D = Target - Now; return D * D < 1.e-8f ? Target : Now + Clamp(D, -Speed * Delta, Speed * Delta); }
	template <class R, class V> static float GetMappedRangeValueClamped(const R& In, const R& Out, V Value)
	{
		const float T = Clamp((float)((Value - In.X) / (In.Y - In.X)), 0.f, 1.f);
		return (float)(Out.X + (Out.Y - Out.X) * T);
	}
	static struct FVector VInterpTo(const struct FVector& Now, const struct FVector& Target, float Delta, float Speed);
	static FRotator RInterpTo(const FRotator& Now, const FRotator& Target, float Delta, float Speed);
	static FRotator RInterpConstantTo(const FRotator& Now, const FRotator& Target, float Delta, float Speed);
	static double PointDistToSegment(const struct FVector& P, const struct FVector& A, const struct FVector& B);
};

struct FVector
{
	double X = 0, Y = 0, Z = 0;
	FVector() = default;
	explicit FVector(double V) : X(V), Y(V), Z(V) {}
	FVector(double A, double B, double C) : X(A), Y(B), Z(C) {}
	explicit FVector(const FVector4& V) : X(V.X), Y(V.Y), Z(V.Z) {}
	inline FVector(const FVector2D& V, double C);
	FVector operator+(const FVector& O) const { return { X + O.X, Y + O.Y, Z + O.Z }; }
	FVector operator-(const FVector& O) const { return { X - O.X, Y - O.Y, Z - O.Z }; }
	FVector operator*(const FVector& O) const { return { X * O.X, Y * O.Y, Z * O.Z }; }
	FVector operator*(double K) const { return { X * K, Y * K, Z * K }; }
	FVector operator/(double K) const { return { X / K, Y / K, Z / K }; }
	FVector operator-() const { return { -X, -Y, -Z }; }
	FVector& operator+=(const FVector& O) { return *this = *this + O; }
	FVector& operator-=(const FVector& O) { return *this = *this - O; }
	FVector& operator*=(double K) { return *this = *this * K; }
	FVector& operator/=(double K) { return *this = *this / K; }
	double operator|(const FVector& O) const { return X * O.X + Y * O.Y + Z * O.Z; }
	FVector operator^(const FVector& O) const { return { Y * O.Z - Z * O.Y, Z * O.X - X * O.Z, X * O.Y - Y * O.X }; }
	bool operator==(const FVector& O) const { return X == O.X && Y == O.Y && Z == O.Z; }
	bool operator!=(const FVector& O) const { return !(*this == O); }
	double& operator[](int32 I) { return (&X)[I]; }
	double operator[](int32 I) const { return (&X)[I]; }
	double SizeSquared() const { return *this | *this; }
	double Size() const { return std::sqrt(SizeSquared()); }
	double Length() const { return Size(); }
	double Size2D() const { return std::sqrt(X * X + Y * Y); }
	double SizeSquared2D() const { return X * X + Y * Y; }
	bool IsNearlyZero(double E = 1e-4) const { return std::fabs(X) <= E && std::fabs(Y) <= E && std::fabs(Z) <= E; }
	bool IsZero() const { return X == 0 && Y == 0 && Z == 0; }
	bool Equals(const FVector& O, double E = 1e-4) const { return (*this - O).IsNearlyZero(E); }
	bool ContainsNaN() const { return !std::isfinite(X) || !std::isfinite(Y) || !std::isfinite(Z); }
	inline FVector GetSafeNormal(double E = 1e-8) const;
	inline FVector GetSafeNormal(double E, const FVector& Else) const;
	FVector GetSafeNormal2D(double E = 1e-8) const { return FVector(X, Y, 0).GetSafeNormal(E); }
	FVector GetAbs() const { return { std::fabs(X), std::fabs(Y), std::fabs(Z) }; }
	double GetMax() const { return std::max({ X, Y, Z }); }
	double GetAbsMax() const { return GetAbs().GetMax(); }
	bool Normalize(double E = 1e-8) { const double S = SizeSquared(); if (S < E) return false; *this /= std::sqrt(S); return true; }
	FVector GetClampedToMaxSize(double M) const { const double S = Size(); return M <= 0 ? FVector() : (S > M ? *this * (M / S) : *this); }
	inline FRotator Rotation() const;
	inline FQuat ToOrientationQuat() const;
	FString ToString() const { return FString::Printf("X=%.3f Y=%.3f Z=%.3f", X, Y, Z); }
	FString ToCompactString() const { return FString::Printf("V(X=%.2f, Y=%.2f, Z=%.2f)", X, Y, Z); }
	static double DotProduct(const FVector& A, const FVector& B) { return A | B; }
	static FVector CrossProduct(const FVector& A, const FVector& B) { return A ^ B; }
	static double Dist(const FVector& A, const FVector& B) { return (A - B).Size(); }
	static double Distance(const FVector& A, const FVector& B) { return (A - B).Size(); }
	static double DistSquared(const FVector& A, const FVector& B) { return (A - B).SizeSquared(); }
	static double Dist2D(const FVector& A, const FVector& B) { return (A - B).Size2D(); }
	static double DistSquared2D(const FVector& A, const FVector& B) { return (A - B).SizeSquared2D(); }
	static const FVector ZeroVector, OneVector, UpVector, DownVector, ForwardVector, RightVector;
};
inline const FVector FVector::ZeroVector{}, FVector::OneVector{ 1, 1, 1 }, FVector::UpVector{ 0, 0, 1 }, FVector::DownVector{ 0, 0, -1 },
	FVector::ForwardVector{ 1, 0, 0 }, FVector::RightVector{ 0, 1, 0 };
inline FVector operator*(double K, const FVector& V) { return V * K; }
inline FVector FVector::GetSafeNormal(double E, const FVector& Else) const { const double S = SizeSquared(); return S < E ? Else : *this / std::sqrt(S); }
inline FVector FVector::GetSafeNormal(double E) const { return GetSafeNormal(E, FVector()); }

struct FVector2D
{
	double X = 0, Y = 0;
	FVector2D() = default;
	FVector2D(double A, double B) : X(A), Y(B) {}
	explicit FVector2D(const FVector& V) : X(V.X), Y(V.Y) {}
	FVector2D operator+(const FVector2D& O) const { return { X + O.X, Y + O.Y }; }
	FVector2D operator-(const FVector2D& O) const { return { X - O.X, Y - O.Y }; }
	FVector2D operator*(double K) const { return { X * K, Y * K }; }
	FVector2D operator/(double K) const { return { X / K, Y / K }; }
	FVector2D& operator+=(const FVector2D& O) { return *this = *this + O; }
	bool operator==(const FVector2D& O) const { return X == O.X && Y == O.Y; }
	double operator|(const FVector2D& O) const { return X * O.X + Y * O.Y; }
	bool ContainsNaN() const { return !std::isfinite(X) || !std::isfinite(Y); }
	double Size() const { return std::sqrt(X * X + Y * Y); }
	double Length() const { return Size(); }
	double SizeSquared() const { return X * X + Y * Y; }
	bool IsNearlyZero(double E = 1e-4) const { return std::fabs(X) <= E && std::fabs(Y) <= E; }
	FVector2D GetSafeNormal(double E = 1e-8) const { const double S = SizeSquared(); return S < E ? FVector2D() : *this / std::sqrt(S); }
	static double DotProduct(const FVector2D& A, const FVector2D& B) { return A | B; }
	static double Distance(const FVector2D& A, const FVector2D& B) { return (A - B).Size(); }
	static double DistSquared(const FVector2D& A, const FVector2D& B) { return (A - B).SizeSquared(); }
	static const FVector2D ZeroVector, UnitVector;
};
inline const FVector2D FVector2D::ZeroVector{}, FVector2D::UnitVector{ 1, 1 };
inline FVector::FVector(const FVector2D& V, double C) : X(V.X), Y(V.Y), Z(C) {}

struct FRotator
{
	double Pitch = 0, Yaw = 0, Roll = 0;
	FRotator() = default;
	FRotator(double P, double Y, double R) : Pitch(P), Yaw(Y), Roll(R) {}
	explicit inline FRotator(const FQuat& Q);
	FRotator operator+(const FRotator& O) const { return { Pitch + O.Pitch, Yaw + O.Yaw, Roll + O.Roll }; }
	FRotator operator-(const FRotator& O) const { return { Pitch - O.Pitch, Yaw - O.Yaw, Roll - O.Roll }; }
	FRotator operator*(double K) const { return { Pitch * K, Yaw * K, Roll * K }; }
	FRotator& operator+=(const FRotator& O) { return *this = *this + O; }
	bool operator==(const FRotator& O) const { return Pitch == O.Pitch && Yaw == O.Yaw && Roll == O.Roll; }
	static double NormalizeAxis(double A) { A = std::fmod(A, 360.0); if (A < 0) A += 360.0; return A > 180.0 ? A - 360.0 : A; }
	static double ClampAxis(double A) { A = std::fmod(A, 360.0); return A < 0 ? A + 360.0 : A; }
	FRotator GetNormalized() const { return { NormalizeAxis(Pitch), NormalizeAxis(Yaw), NormalizeAxis(Roll) }; }
	void Normalize() { *this = GetNormalized(); }
	bool IsNearlyZero(double E = 1e-4) const { const FRotator N = GetNormalized(); return std::fabs(N.Pitch) <= E && std::fabs(N.Yaw) <= E && std::fabs(N.Roll) <= E; }
	bool Equals(const FRotator& O, double E = 1e-4) const { return (*this - O).IsNearlyZero(E); }
	inline FVector Vector() const;
	inline FQuat Quaternion() const;
	inline FVector RotateVector(const FVector& V) const;
	inline FVector UnrotateVector(const FVector& V) const;
	FString ToCompactString() const { return FString::Printf("R(P=%.2f, Y=%.2f, R=%.2f)", Pitch, Yaw, Roll); }
	static const FRotator ZeroRotator;
};
inline const FRotator FRotator::ZeroRotator{};

struct FQuat
{
	double X = 0, Y = 0, Z = 0, W = 1;
	FQuat() = default;
	FQuat(double A, double B, double C, double D) : X(A), Y(B), Z(C), W(D) {}
	FQuat(const FVector& Axis, double Angle) { const double S = std::sin(Angle / 2); X = Axis.X * S; Y = Axis.Y * S; Z = Axis.Z * S; W = std::cos(Angle / 2); }
	explicit FQuat(const FRotator& R)
	{
		const double H = 3.14159265358979323846 / 360.0;
		const double SP = std::sin(R.Pitch * H), CP = std::cos(R.Pitch * H), SY = std::sin(R.Yaw * H), CY = std::cos(R.Yaw * H),
			SR = std::sin(R.Roll * H), CR = std::cos(R.Roll * H);
		X = CR * SP * SY - SR * CP * CY;
		Y = -CR * SP * CY - SR * CP * SY;
		Z = CR * CP * SY - SR * SP * CY;
		W = CR * CP * CY + SR * SP * SY;
	}
	/** A * B turns by B first. */
	FQuat operator*(const FQuat& B) const
	{
		return { W * B.X + X * B.W + Y * B.Z - Z * B.Y, W * B.Y - X * B.Z + Y * B.W + Z * B.X, W * B.Z + X * B.Y - Y * B.X + Z * B.W, W * B.W - X * B.X - Y * B.Y - Z * B.Z };
	}
	FVector RotateVector(const FVector& V) const { const FVector Q(X, Y, Z), T = (Q ^ V) * 2.0; return V + T * W + (Q ^ T); }
	FVector operator*(const FVector& V) const { return RotateVector(V); }
	FVector UnrotateVector(const FVector& V) const { return Inverse().RotateVector(V); }
	FQuat Inverse() const { return { -X, -Y, -Z, W }; }
	FQuat GetNormalized() const { const double S = std::sqrt(X * X + Y * Y + Z * Z + W * W); return S < 1e-12 ? FQuat() : FQuat(X / S, Y / S, Z / S, W / S); }
	void Normalize() { *this = GetNormalized(); }
	FRotator Rotator() const { return FRotator(*this); }
	FVector GetAxisX() const { return RotateVector({ 1, 0, 0 }); }
	FVector GetAxisY() const { return RotateVector({ 0, 1, 0 }); }
	FVector GetAxisZ() const { return RotateVector({ 0, 0, 1 }); }
	FVector GetForwardVector() const { return GetAxisX(); }
	FVector GetRightVector() const { return GetAxisY(); }
	FVector GetUpVector() const { return GetAxisZ(); }
	static FQuat FindBetweenNormals(const FVector& A, const FVector& B)
	{
		const double D = 1.0 + (A | B);
		if (D < 1e-6) return std::fabs(A.X) > std::fabs(A.Y) ? FQuat(-A.Z, 0, A.X, 0).GetNormalized() : FQuat(0, -A.Z, A.Y, 0).GetNormalized();
		const FVector C = A ^ B;
		return FQuat(C.X, C.Y, C.Z, D).GetNormalized();
	}
	static FQuat FindBetweenVectors(const FVector& A, const FVector& B) { return FindBetweenNormals(A.GetSafeNormal(), B.GetSafeNormal()); }
	static FQuat FindBetween(const FVector& A, const FVector& B) { return FindBetweenVectors(A, B); }
	static FQuat Slerp(const FQuat& A, FQuat B, double T)
	{
		double C = A.X * B.X + A.Y * B.Y + A.Z * B.Z + A.W * B.W;
		if (C < 0) { C = -C; B = { -B.X, -B.Y, -B.Z, -B.W }; }
		double P = 1 - T, Q = T;
		if (C < 0.9999) { const double O = std::acos(C), S = 1 / std::sin(O); P = std::sin((1 - T) * O) * S; Q = std::sin(T * O) * S; }
		return FQuat(A.X * P + B.X * Q, A.Y * P + B.Y * Q, A.Z * P + B.Z * Q, A.W * P + B.W * Q).GetNormalized();
	}
	static const FQuat Identity;
};
inline const FQuat FQuat::Identity{};
inline FRotator::FRotator(const FQuat& Q)
{
	const double Test = Q.Z * Q.X - Q.W * Q.Y, YawY = 2.0 * (Q.W * Q.Z + Q.X * Q.Y), YawX = 1.0 - 2.0 * (Q.Y * Q.Y + Q.Z * Q.Z), D = 180.0 / 3.14159265358979323846;
	Yaw = std::atan2(YawY, YawX) * D;
	if (Test < -0.4999995) { Pitch = -90.0; Roll = NormalizeAxis(-Yaw - 2.0 * std::atan2(Q.X, Q.W) * D); }
	else if (Test > 0.4999995) { Pitch = 90.0; Roll = NormalizeAxis(Yaw - 2.0 * std::atan2(Q.X, Q.W) * D); }
	else { Pitch = std::asin(2.0 * Test) * D; Roll = std::atan2(-2.0 * (Q.W * Q.X + Q.Y * Q.Z), 1.0 - 2.0 * (Q.X * Q.X + Q.Y * Q.Y)) * D; }
}
inline FQuat FRotator::Quaternion() const { return FQuat(*this); }
inline FVector FRotator::RotateVector(const FVector& V) const { return FQuat(*this).RotateVector(V); }
inline FVector FRotator::UnrotateVector(const FVector& V) const { return FQuat(*this).UnrotateVector(V); }
inline FVector FRotator::Vector() const
{
	const double D = 3.14159265358979323846 / 180.0;
	return { std::cos(Pitch * D) * std::cos(Yaw * D), std::cos(Pitch * D) * std::sin(Yaw * D), std::sin(Pitch * D) };
}
inline FRotator FVector::Rotation() const { const double D = 180.0 / 3.14159265358979323846; return { std::atan2(Z, std::sqrt(X * X + Y * Y)) * D, std::atan2(Y, X) * D, 0 }; }
inline FQuat FVector::ToOrientationQuat() const { return FQuat(Rotation()); }
inline float FMath::FixedTurn(float Now, float Wish, float Step)
{
	const float D = FindDeltaAngleDegrees(Now, Wish);
	return Step == 0.f ? Now : (float)FRotator::NormalizeAxis(Now + Clamp(D, -std::fabs(Step), std::fabs(Step)));
}
inline FVector FMath::VInterpTo(const FVector& Now, const FVector& Target, float Delta, float Speed)
{
	const FVector D = Target - Now;
	return Speed <= 0.f || D.SizeSquared() < 1e-4 ? Target : Now + D * Clamp(Delta * Speed, 0.f, 1.f);
}
inline FRotator FMath::RInterpTo(const FRotator& Now, const FRotator& Target, float Delta, float Speed)
{
	if (Delta == 0.f) return Now;
	const FRotator D = (Target - Now).GetNormalized();
	return Speed <= 0.f || D.IsNearlyZero() ? Target : (Now + D * Clamp(Delta * Speed, 0.f, 1.f)).GetNormalized();
}
inline FRotator FMath::RInterpConstantTo(const FRotator& Now, const FRotator& Target, float Delta, float Speed)
{
	if (Delta == 0.f || Now == Target) return Now;
	if (Speed <= 0.f) return Target;
	const FRotator D = (Target - Now).GetNormalized();
	const double S = Speed * Delta;
	return (Now + FRotator(Clamp(D.Pitch, -S, S), Clamp(D.Yaw, -S, S), Clamp(D.Roll, -S, S))).GetNormalized();
}
inline double FMath::PointDistToSegment(const FVector& P, const FVector& A, const FVector& B)
{
	const FVector D = B - A;
	const double L = D.SizeSquared();
	return ((L > 0 ? A + D * Clamp(((P - A) | D) / L, 0.0, 1.0) : A) - P).Size();
}

struct FBox
{
	FVector Min, Max;
	bool IsValid = false;
	FBox() = default;
	explicit FBox(int) {}
	FBox(const FVector& A, const FVector& B) : Min(A), Max(B), IsValid(true) {}
	FBox& operator+=(const FVector& P)
	{
		Min = IsValid ? FVector(std::min(Min.X, P.X), std::min(Min.Y, P.Y), std::min(Min.Z, P.Z)) : P;
		Max = IsValid ? FVector(std::max(Max.X, P.X), std::max(Max.Y, P.Y), std::max(Max.Z, P.Z)) : P;
		IsValid = true;
		return *this;
	}
	FVector GetCenter() const { return (Min + Max) * 0.5; }
	FVector GetExtent() const { return (Max - Min) * 0.5; }
	FVector GetSize() const { return Max - Min; }
	bool IsInside(const FVector& P) const { return P.X > Min.X && P.X < Max.X && P.Y > Min.Y && P.Y < Max.Y && P.Z > Min.Z && P.Z < Max.Z; }
};
struct FBoxSphereBounds { FVector Origin, BoxExtent; double SphereRadius = 0; FBox GetBox() const { return FBox(Origin - BoxExtent, Origin + BoxExtent); } };
struct FMatrix
{
	FVector Axis[3] = { { 1, 0, 0 }, { 0, 1, 0 }, { 0, 0, 1 } }, Origin;
	FVector GetUnitAxis(EAxis::Type A) const { return Axis[A - 1].GetSafeNormal(); }
	FVector GetScaledAxis(EAxis::Type A) const { return Axis[A - 1]; }
	FVector TransformVector(const FVector& V) const { return Axis[0] * V.X + Axis[1] * V.Y + Axis[2] * V.Z; }
	FVector TransformPosition(const FVector& V) const { return TransformVector(V) + Origin; }
	FQuat ToQuat() const
	{
		const FVector &X = Axis[0], &Y = Axis[1], &Z = Axis[2];
		const double T = X.X + Y.Y + Z.Z;
		if (T > 0) { const double S = std::sqrt(T + 1) * 2; return FQuat((Y.Z - Z.Y) / S, (Z.X - X.Z) / S, (X.Y - Y.X) / S, S / 4); }
		if (X.X > Y.Y && X.X > Z.Z) { const double S = std::sqrt(1 + X.X - Y.Y - Z.Z) * 2; return FQuat(S / 4, (X.Y + Y.X) / S, (Z.X + X.Z) / S, (Y.Z - Z.Y) / S); }
		if (Y.Y > Z.Z) { const double S = std::sqrt(1 + Y.Y - X.X - Z.Z) * 2; return FQuat((X.Y + Y.X) / S, S / 4, (Y.Z + Z.Y) / S, (Z.X - X.Z) / S); }
		const double S = std::sqrt(1 + Z.Z - X.X - Y.Y) * 2;
		return FQuat((Z.X + X.Z) / S, (Y.Z + Z.Y) / S, S / 4, (X.Y - Y.X) / S);
	}
	FRotator Rotator() const { return FRotator(ToQuat()); }
};
struct FRotationMatrix : FMatrix
{
	explicit FRotationMatrix(const FRotator& R) { const FQuat Q(R); Axis[0] = Q.GetAxisX(); Axis[1] = Q.GetAxisY(); Axis[2] = Q.GetAxisZ(); }
	static FMatrix From(FVector X, FVector Y, FVector Z) { FMatrix M; M.Axis[0] = X; M.Axis[1] = Y; M.Axis[2] = Z; return M; }
	static FVector Other(const FVector& Z) { return std::fabs(Z.Z) < 0.9999 ? FVector(0, 0, 1) : FVector(1, 0, 0); }
	static FMatrix MakeFromX(const FVector& In) { const FVector X = In.GetSafeNormal(), Y = (Other(X) ^ X).GetSafeNormal(); return From(X, Y, X ^ Y); }
	static FMatrix MakeFromZ(const FVector& In) { const FVector Z = In.GetSafeNormal(), X = (Other(Z) - Z * (Other(Z) | Z)).GetSafeNormal(); return From(X, Z ^ X, Z); }
	static FMatrix MakeFromXZ(const FVector& A, const FVector& B) { const FVector X = A.GetSafeNormal(), Y = (B ^ X).GetSafeNormal(); return From(X, Y, X ^ Y); }
	static FMatrix MakeFromZX(const FVector& A, const FVector& B) { const FVector Z = A.GetSafeNormal(), Y = (Z ^ B).GetSafeNormal(); return From(Y ^ Z, Y, Z); }
	static FMatrix MakeFromXY(const FVector& A, const FVector& B) { const FVector X = A.GetSafeNormal(), Z = (X ^ B).GetSafeNormal(); return From(X, Z ^ X, Z); }
};
struct FTransform
{
	FQuat Q;
	FVector T, S = FVector(1, 1, 1);
	FTransform() = default;
	explicit FTransform(const FVector& L) : T(L) {}
	explicit FTransform(const FQuat& R) : Q(R) {}
	explicit FTransform(const FRotator& R) : Q(R) {}
	FTransform(const FQuat& R, const FVector& L, const FVector& Sc = FVector(1, 1, 1)) : Q(R), T(L), S(Sc) {}
	FTransform(const FRotator& R, const FVector& L, const FVector& Sc = FVector(1, 1, 1)) : Q(R), T(L), S(Sc) {}
	/** This first, then Parent. */
	FTransform operator*(const FTransform& Parent) const { return { Parent.Q * Q, Parent.TransformPosition(T), S * Parent.S }; }
	FVector TransformPosition(const FVector& V) const { return Q.RotateVector(V * S) + T; }
	FVector TransformPositionNoScale(const FVector& V) const { return Q.RotateVector(V) + T; }
	FVector TransformVector(const FVector& V) const { return Q.RotateVector(V * S); }
	FVector TransformVectorNoScale(const FVector& V) const { return Q.RotateVector(V); }
	FVector InverseTransformPosition(const FVector& V) const { const FVector L = Q.UnrotateVector(V - T); return { L.X / S.X, L.Y / S.Y, L.Z / S.Z }; }
	FVector InverseTransformPositionNoScale(const FVector& V) const { return Q.UnrotateVector(V - T); }
	FVector InverseTransformVector(const FVector& V) const { const FVector L = Q.UnrotateVector(V); return { L.X / S.X, L.Y / S.Y, L.Z / S.Z }; }
	FVector InverseTransformVectorNoScale(const FVector& V) const { return Q.UnrotateVector(V); }
	FVector GetLocation() const { return T; }
	FVector GetTranslation() const { return T; }
	FQuat GetRotation() const { return Q; }
	FRotator Rotator() const { return FRotator(Q); }
	FVector GetScale3D() const { return S; }
	void SetLocation(const FVector& V) { T = V; }
	void SetTranslation(const FVector& V) { T = V; }
	void SetRotation(const FQuat& R) { Q = R; }
	void SetScale3D(const FVector& V) { S = V; }
	FVector GetUnitAxis(EAxis::Type A) const { return A == EAxis::X ? Q.GetAxisX() : A == EAxis::Y ? Q.GetAxisY() : Q.GetAxisZ(); }
	static const FTransform Identity;
};
inline const FTransform FTransform::Identity{};

struct FColor : DuelFColor
{
	using DuelFColor::DuelFColor;
	FColor() = default;
	FColor(const DuelFColor& C) : DuelFColor(C) {}
	static const FColor White, Black, Red, Green, Blue, Yellow;
};
inline const FColor FColor::White(255, 255, 255), FColor::Black(0, 0, 0), FColor::Red(255, 0, 0), FColor::Green(0, 255, 0), FColor::Blue(0, 0, 255), FColor::Yellow(255, 255, 0);
struct FLinearColor : DuelFLinearColor
{
	using DuelFLinearColor::DuelFLinearColor;
	FLinearColor() = default;
	FLinearColor(const DuelFLinearColor& C) : DuelFLinearColor(C) {}
	FLinearColor(const FColor& C) : DuelFLinearColor(FromSRGBColor(C)) {}
	bool Equals(const FLinearColor& O, float E = 1e-4f) const { return std::fabs(R - O.R) < E && std::fabs(G - O.G) < E && std::fabs(B - O.B) < E && std::fabs(A - O.A) < E; }
	bool operator==(const FLinearColor& O) const { return R == O.R && G == O.G && B == O.B && A == O.A; }
	FLinearColor operator*(float K) const { return DuelFLinearColor::operator*(K); }
	FLinearColor operator+(const FLinearColor& O) const { return DuelFLinearColor::operator+(O); }
	FLinearColor operator-(const FLinearColor& O) const { return { R - O.R, G - O.G, B - O.B, A - O.A }; }
	FColor ToFColor(bool) const { return FColor((uint8)(R * 255), (uint8)(G * 255), (uint8)(B * 255), (uint8)(A * 255)); }
	static FLinearColor LerpUsingHSV(const FLinearColor& A, const FLinearColor& B, float T) { return A + (B - A) * T; }
	static const FLinearColor White, Black, Transparent, Red, Green, Blue, Yellow, Gray;
};
inline const FLinearColor FLinearColor::White(1, 1, 1, 1), FLinearColor::Black(0, 0, 0, 1), FLinearColor::Transparent(0, 0, 0, 0), FLinearColor::Red(1, 0, 0),
	FLinearColor::Green(0, 1, 0), FLinearColor::Blue(0, 0, 1), FLinearColor::Yellow(1, 1, 0), FLinearColor::Gray(0.5f, 0.5f, 0.5f);

// ---- objects and classes ------------------------------------------------------------------------------------------------
struct FShimProperty
{
	std::function<bool(UObject*, const FJsonValue&)> Set;
	std::function<std::string(const UObject*)> Get;
};
class UClass;
struct FObjectInitializer
{
	static const FObjectInitializer& Get() { static FObjectInitializer O; return O; }
	template <class T> const FObjectInitializer& SetDefaultSubobjectClass(const char*) const { return *this; }
};
enum EObjectFlags { RF_NoFlags = 0, RF_Transient = 1, RF_ClassDefaultObject = 2, RF_Public = 4, RF_Standalone = 8 };

/** Never freed: a pointer to a destroyed actor stays readable, and IsValid() says that it is gone. */
class UObject
{
public:
	UClass* ShimClass = nullptr;
	UObject* ShimOuter = nullptr;
	FString ShimName;
	uint32 ShimId;
	bool bShimGone = false;
	UObject();
	virtual ~UObject() = default;
	static UClass* StaticClass();
	UClass* GetClass() const { return ShimClass; }
	FString GetName() const { return ShimName; }
	FName GetFName() const { return ShimName; }
	FString GetPathName() const { return ShimName; }
	uint32 GetUniqueID() const { return ShimId; }
	UObject* GetOuter() const { return ShimOuter; }
	void Rename(const TCHAR* N) { ShimName = N; }
	void Modify() {}
	void MarkAsGarbage() { bShimGone = true; }
	void ConditionalBeginDestroy() { bShimGone = true; }
	void AddToRoot() {}
	void RemoveFromRoot() {}
	bool HasAnyFlags(int) const { return false; }
	bool IsTemplate() const { return false; }
	virtual UWorld* GetWorld() const { return GWorld; }
	template <class T> bool IsA() const { return dynamic_cast<const T*>(this) != nullptr; }
	bool IsA(const UClass* C) const;
	template <class T> T* CreateDefaultSubobject(const TCHAR* Name, bool = false);
	template <class T> T* CreateEditorOnlyDefaultSubobject(const TCHAR* Name) { return nullptr; }
	virtual void PostInitProperties() {}
	virtual void BeginDestroy() {}
};
class UClass : public UObject
{
public:
	UClass* Super = nullptr;
	UObject* (*Make)() = nullptr;
	std::map<std::string, FShimProperty> Properties;
	UObject* Default = nullptr;
	template <class O, class T> void Property(const char* Name, T O::*Member);
	const FShimProperty* Find(const std::string& Name) const
	{
		for (const UClass* C = this; C; C = C->Super) if (auto It = C->Properties.find(Name); It != C->Properties.end()) return &It->second;
		return nullptr;
	}
	bool IsChildOf(const UClass* Other) const { for (const UClass* C = this; C; C = C->Super) if (C == Other) return true; return false; }
	bool ImplementsInterface(const UClass*) const { return true; }
	UObject* GetDefaultObject() { if (!Default && Make) { Default = Make(); Default->ShimClass = this; } return Default; }
	static std::map<std::string, UClass*>& All() { static std::map<std::string, UClass*> M; return M; }
};
inline bool UObject::IsA(const UClass* C) const { return ShimClass && ShimClass->IsChildOf(C); }
template <class T> UClass* ShimClassOf(const char* Name, UClass* Super)
{
	UClass* C = new UClass();
	C->ShimName = Name;
	C->Super = Super;
	if constexpr (std::is_constructible_v<T>) C->Make = []() -> UObject* { return new T(); };
	else if constexpr (std::is_constructible_v<T, const FObjectInitializer&>) C->Make = []() -> UObject* { return new T(FObjectInitializer::Get()); };
	UClass::All()[Name] = C;
	return C;
}
/** The classes of the engine itself: no properties but those a check asks for. */
#define SHIM_CLASS(Name, Base) \
public: \
	typedef Name ThisClass; \
	typedef Base Super; \
	static UClass* StaticClass() { static UClass* C = ShimClassOf<Name>(#Name, Base::StaticClass()); return C; }
template <class T> const T* GetDefault() { return static_cast<const T*>(T::StaticClass()->GetDefaultObject()); }
template <class T> T* GetMutableDefault() { return static_cast<T*>(T::StaticClass()->GetDefaultObject()); }
inline bool IsValid(const UObject* O) { return O && !O->bShimGone; }

template <class T> struct TObjectPtr
{
	typedef T ShimPointer;
	T* P = nullptr;
	TObjectPtr() = default;
	TObjectPtr(std::nullptr_t) {}
	TObjectPtr(T* In) : P(In) {}
	template <class U, class = std::enable_if_t<std::is_convertible_v<U*, T*>>> TObjectPtr(const TObjectPtr<U>& O) : P(O.P) {}
	T* Get() const { return P; }
	T* operator->() const { return P; }
	T& operator*() const { return *P; }
	operator T*() const { return P; }
};
template <class T> bool IsValid(const TObjectPtr<T>& O) { return IsValid((const UObject*)O.Get()); }
template <class To, class From> auto Cast(From* P) -> std::conditional_t<std::is_const_v<From>, const To*, To*>
{
	return dynamic_cast<std::conditional_t<std::is_const_v<From>, const To*, To*>>(P);
}
template <class To, class From> To* Cast(const TObjectPtr<From>& P) { return dynamic_cast<To*>(P.Get()); }
template <class To, class From> auto CastChecked(From* P) { auto* R = Cast<To>(P); check(R); return R; }
template <class T> class TWeakObjectPtr
{
	T* P = nullptr;
public:
	TWeakObjectPtr() = default;
	TWeakObjectPtr(std::nullptr_t) {}
	TWeakObjectPtr(T* In) : P(In) {}
	template <class U, class = std::enable_if_t<std::is_convertible_v<U*, T*>>> TWeakObjectPtr(const TObjectPtr<U>& O) : P(O.P) {}
	template <class U, class = std::enable_if_t<std::is_convertible_v<U*, T*>>> TWeakObjectPtr(const TWeakObjectPtr<U>& O) : P(O.Get()) {}
	/** (from void*: T may still be incomplete here) */
	bool IsValid() const { return P && !((const UObject*)P)->bShimGone; }
	bool IsStale() const { return P && !IsValid(); }
	T* Get() const { return IsValid() ? P : nullptr; }
	T* operator->() const { return Get(); }
	T& operator*() const { return *Get(); }
	explicit operator bool() const { return IsValid(); }
	void Reset() { P = nullptr; }
	bool operator==(const TWeakObjectPtr& O) const { return Get() == O.Get(); }
	bool operator==(const T* O) const { return Get() == O; }
	friend uint32 GetTypeHash(const TWeakObjectPtr& O) { return (uint32)std::hash<const void*>()(O.P); }
};
template <class T> struct TStrongObjectPtr : TObjectPtr<T> { using TObjectPtr<T>::TObjectPtr; bool IsValid() const { return this->P; } void Reset(T* N = nullptr) { this->P = N; } };
template <class T> struct TSubclassOf
{
	UClass* C = nullptr;
	TSubclassOf(UClass* In = nullptr) : C(In) {}
	UClass* Get() const { return C; }
	UClass* operator*() const { return C; }
	operator UClass*() const { return C; }
};
template <class T> struct TSoftObjectPtr { FString Path; TSoftObjectPtr() = default; T* LoadSynchronous() const; bool IsNull() const { return Path.IsEmpty(); } FString ToString() const { return Path; } };
struct FSoftObjectPath { FString Path; FSoftObjectPath() = default; FSoftObjectPath(const FString& P) : Path(P) {} FString ToString() const { return Path; } UObject* TryLoad() const; bool IsValid() const { return !Path.IsEmpty(); } };

template <class T> T* ShimMake(UObject* Outer, const FString& Name, UClass* Class = nullptr)
{
	if (!Class) Class = T::StaticClass();
	T* O = static_cast<T*>(Class->Make());
	O->ShimClass = Class;
	O->ShimOuter = Outer;
	O->ShimName = Name.IsEmpty() ? FString::Printf("%s_%u", *Class->ShimName, O->ShimId) : Name;
	return O;
}
template <class T> T* NewObject(UObject* Outer = nullptr, const FName& Name = FName(), int = 0);
template <class T> T* NewObject(UObject* Outer, UClass* Class, const FName& Name = FName(), int = 0);
inline UObject* GetTransientPackage() { static UObject P; return &P; }
class UInterface : public UObject { SHIM_CLASS(UInterface, UObject) };
class UPackage : public UObject { SHIM_CLASS(UPackage, UObject) };

// ---- values from and to Python ------------------------------------------------------------------------------------------
template <class E> const std::vector<std::pair<std::string, int>>& ShimEnum(E) { static const std::vector<std::pair<std::string, int>> None; return None; }
UObject* ShimAsset(const std::string& Path, UClass* Class);
struct FShimMesh;
template <class T> struct TShimValue
{
	static bool Set(T& Out, const FJsonValue& V)
	{
		if constexpr (std::is_same_v<T, bool>) { Out = V.AsBool(); return true; }
		else if constexpr (std::is_enum_v<T>)
		{
			const std::string S = *V.AsString(), Name = S.substr(S.rfind('.') + 1);
			for (const auto& [N, Value] : ShimEnum(Out)) if (N == Name) { Out = (T)Value; return true; }
			return false;
		}
		else if constexpr (std::is_arithmetic_v<T>) { Out = (T)V.AsNumber(); return true; }
		else return false;
	}
	static std::string Get(const T& V)
	{
		if constexpr (std::is_same_v<T, bool>) return V ? "true" : "false";
		else if constexpr (std::is_enum_v<T>)
		{
			for (const auto& [N, Value] : ShimEnum(V)) if (Value == (int)V) return "\"" + N + "\"";
			return std::to_string((int)V);
		}
		else if constexpr (std::is_arithmetic_v<T>)
		{
			char B[64];
			std::snprintf(B, sizeof(B), std::is_same_v<T, float> ? "%.9g" : "%.17g", (double)V);
			return std::isfinite((double)V) ? B : "null";
		}
		else return "null";
	}
};
std::string ShimQuote(const std::string& S);
std::string ShimNumbers(std::initializer_list<double> V);
inline double ShimNumber(const FJsonValue& V, int32 I) { const auto& A = V.AsArray(); return I < A.Num() ? A[I]->AsNumber() : 0.0; }
template <> struct TShimValue<FString>
{
	static bool Set(FString& Out, const FJsonValue& V) { Out = V.AsString(); return true; }
	static std::string Get(const FString& V) { return ShimQuote(*V); }
};
template <> struct TShimValue<FVector>
{
	static bool Set(FVector& Out, const FJsonValue& V) { Out = { ShimNumber(V, 0), ShimNumber(V, 1), ShimNumber(V, 2) }; return true; }
	static std::string Get(const FVector& V) { return ShimNumbers({ V.X, V.Y, V.Z }); }
};
template <> struct TShimValue<FVector2D>
{
	static bool Set(FVector2D& Out, const FJsonValue& V) { Out = { ShimNumber(V, 0), ShimNumber(V, 1) }; return true; }
	static std::string Get(const FVector2D& V) { return ShimNumbers({ V.X, V.Y }); }
};
template <> struct TShimValue<FRotator>
{
	static bool Set(FRotator& Out, const FJsonValue& V) { Out = { ShimNumber(V, 0), ShimNumber(V, 1), ShimNumber(V, 2) }; return true; }
	static std::string Get(const FRotator& V) { return ShimNumbers({ V.Pitch, V.Yaw, V.Roll }); }
};
template <> struct TShimValue<FLinearColor>
{
	static bool Set(FLinearColor& Out, const FJsonValue& V) { Out = { (float)ShimNumber(V, 0), (float)ShimNumber(V, 1), (float)ShimNumber(V, 2), (float)ShimNumber(V, 3) }; return true; }
	static std::string Get(const FLinearColor& V) { return ShimNumbers({ V.R, V.G, V.B, V.A }); }
};
template <class T> struct TShimValue<TArray<T>>
{
	static bool Set(TArray<T>& Out, const FJsonValue& V)
	{
		Out.Reset();
		bool bOk = true;
		for (const auto& E : V.AsArray()) { T X{}; bOk &= TShimValue<T>::Set(X, *E); Out.Add(X); }
		return bOk;
	}
	static std::string Get(const TArray<T>& V) { std::string S = "["; for (const T& E : V) S += (S.size() > 1 ? "," : "") + TShimValue<T>::Get(E); return S + "]"; }
};
template <class T> struct TShimValue<TObjectPtr<T>>
{
	/** An asset by its path, or an actor of the level by "@name". */
	static bool Set(TObjectPtr<T>& Out, const FJsonValue& V);
	static std::string Get(const TObjectPtr<T>& V) { return V.Get() ? ShimQuote(*((const UObject*)V.Get())->GetName()) : "null"; }
};
template <class T> struct TShimValue<TWeakObjectPtr<T>>
{
	static bool Set(TWeakObjectPtr<T>&, const FJsonValue&) { return false; }
	static std::string Get(const TWeakObjectPtr<T>& V) { return V.Get() ? ShimQuote(*((const UObject*)V.Get())->GetName()) : "null"; }
};
template <class T> struct TShimValue<TSubclassOf<T>>
{
	static bool Set(TSubclassOf<T>& Out, const FJsonValue& V)
	{
		const std::string N = *V.AsString();
		for (const auto& [Name, C] : UClass::All()) if (Name.substr(1) == N) { Out = C; return true; }
		return false;
	}
	static std::string Get(const TSubclassOf<T>& V) { return V.C ? ShimQuote(*V.C->GetName()) : "null"; }
};
template <class O, class T> void UClass::Property(const char* Name, T O::*Member)
{
	Properties[Name] = { [Member](UObject* P, const FJsonValue& V) { return TShimValue<T>::Set(static_cast<O*>(P)->*Member, V); },
		[Member](const UObject* P) { return TShimValue<T>::Get(static_cast<const O*>(P)->*Member); } };
}

// ---- delegates ----------------------------------------------------------------------------------------------------------
struct FDelegateHandle { uint64 Id = 0; bool IsValid() const { return Id != 0; } void Reset() { Id = 0; } bool operator==(const FDelegateHandle& O) const { return Id == O.Id; } };
inline uint64 ShimNextHandle() { static uint64 N = 0; return ++N; }
template <class U> bool ShimAlive(const U* O) { if constexpr (std::is_base_of_v<UObject, U>) return !O->bShimGone; else return true; }

template <class R, class... P> struct TShimDelegate
{
	std::function<R(P...)> Call;
	std::function<bool()> Alive;
	const void* Object = nullptr;
	bool IsBound() const { return (bool)Call && (!Alive || Alive()); }
	void Unbind() { Call = nullptr; Alive = nullptr; Object = nullptr; }
	R Execute(P... A) const { return Call(A...); }
	bool ExecuteIfBound(P... A) const { if (!IsBound()) return false; Call(A...); return true; }
	template <class U, class F, class... X> void BindUObject(U* O, F Fn, X... Extra)
	{
		Object = O;
		Call = [O, Fn, Extra...](P... A) -> R { return (O->*Fn)(A..., Extra...); };
		Alive = [O] { return ShimAlive(O); };
	}
	template <class U, class F, class... X> void BindRaw(U* O, F Fn, X... Extra) { BindUObject(O, Fn, Extra...); Alive = nullptr; }
	template <class F, class... X> void BindLambda(F Fn, X... Extra) { Object = nullptr; Alive = nullptr; Call = [Fn, Extra...](P... A) mutable -> R { return Fn(A..., Extra...); }; }
	template <class F> void BindStatic(F Fn) { BindLambda(Fn); }
	template <class U, class F> void BindWeakLambda(U* O, F Fn) { BindLambda(Fn); Object = O; Alive = [O] { return ShimAlive(O); }; }
	template <class U, class F, class... X> static TShimDelegate CreateUObject(U* O, F Fn, X... E) { TShimDelegate D; D.BindUObject(O, Fn, E...); return D; }
	template <class U, class F, class... X> static TShimDelegate CreateRaw(U* O, F Fn, X... E) { TShimDelegate D; D.BindRaw(O, Fn, E...); return D; }
	template <class F, class... X> static TShimDelegate CreateLambda(F Fn, X... E) { TShimDelegate D; D.BindLambda(Fn, E...); return D; }
	template <class F> static TShimDelegate CreateStatic(F Fn) { TShimDelegate D; D.BindLambda(Fn); return D; }
	template <class U, class F> static TShimDelegate CreateWeakLambda(U* O, F Fn) { TShimDelegate D; D.BindWeakLambda(O, Fn); return D; }
};
template <class... P> struct TShimMulti
{
	struct FBinding { uint64 Id; TShimDelegate<void, P...> D; };
	std::vector<FBinding> Bound;
	FDelegateHandle Add(TShimDelegate<void, P...> D) { Bound.push_back({ ShimNextHandle(), D }); return { Bound.back().Id }; }
	/** AddDynamic is a macro in the engine; as a member template the call sites read the same. */
	template <class U, class F> void AddDynamic(U* O, F Fn) { Add(TShimDelegate<void, P...>::CreateUObject(O, Fn)); }
	template <class U, class F> void AddUniqueDynamic(U* O, F Fn) { RemoveAll(O); AddDynamic(O, Fn); }
	template <class U, class F> void RemoveDynamic(U* O, F) { RemoveAll(O); }
	template <class U, class F, class... X> FDelegateHandle AddUObject(U* O, F Fn, X... E) { return Add(TShimDelegate<void, P...>::CreateUObject(O, Fn, E...)); }
	template <class U, class F> FDelegateHandle AddRaw(U* O, F Fn) { return Add(TShimDelegate<void, P...>::CreateRaw(O, Fn)); }
	template <class F> FDelegateHandle AddLambda(F Fn) { return Add(TShimDelegate<void, P...>::CreateLambda(Fn)); }
	template <class U, class F> FDelegateHandle AddWeakLambda(U* O, F Fn) { return Add(TShimDelegate<void, P...>::CreateWeakLambda(O, Fn)); }
	void Remove(FDelegateHandle H) { Bound.erase(std::remove_if(Bound.begin(), Bound.end(), [H](const FBinding& B) { return B.Id == H.Id; }), Bound.end()); }
	void RemoveAll(const void* O) { Bound.erase(std::remove_if(Bound.begin(), Bound.end(), [O](const FBinding& B) { return B.D.Object == O; }), Bound.end()); }
	template <class U, class F> bool IsAlreadyBound(U* O, F) const { for (const FBinding& B : Bound) if (B.D.Object == O) return true; return false; }
	void Clear() { Bound.clear(); }
	bool IsBound() const { return !Bound.empty(); }
	void Broadcast(P... A) const { const auto Copy = Bound; for (const FBinding& B : Copy) B.D.ExecuteIfBound(A...); }
};
#undef DECLARE_DYNAMIC_MULTICAST_DELEGATE
#undef DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam
#undef DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams
#undef DECLARE_DYNAMIC_MULTICAST_DELEGATE_ThreeParams
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE(N) struct N : TShimMulti<> {}
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(N, A, a) struct N : TShimMulti<A> {}
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(N, A, a, B, b) struct N : TShimMulti<A, B> {}
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE_ThreeParams(N, A, a, B, b, C, c) struct N : TShimMulti<A, B, C> {}
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE_FourParams(N, A, a, B, b, C, c, D, d) struct N : TShimMulti<A, B, C, D> {}
#define DECLARE_MULTICAST_DELEGATE(N) typedef TShimMulti<> N
#define DECLARE_MULTICAST_DELEGATE_OneParam(N, A) typedef TShimMulti<A> N
#define DECLARE_MULTICAST_DELEGATE_TwoParams(N, A, B) typedef TShimMulti<A, B> N
#define DECLARE_MULTICAST_DELEGATE_ThreeParams(N, A, B, C) typedef TShimMulti<A, B, C> N
#define DECLARE_DELEGATE(N) typedef TShimDelegate<void> N
#define DECLARE_DELEGATE_OneParam(N, A) typedef TShimDelegate<void, A> N
#define DECLARE_DELEGATE_TwoParams(N, A, B) typedef TShimDelegate<void, A, B> N
#define DECLARE_DELEGATE_ThreeParams(N, A, B, C) typedef TShimDelegate<void, A, B, C> N
#define DECLARE_DELEGATE_RetVal(R, N) typedef TShimDelegate<R> N
#define DECLARE_DELEGATE_RetVal_OneParam(R, N, A) typedef TShimDelegate<R, A> N
#define DECLARE_DELEGATE_RetVal_TwoParams(R, N, A, B) typedef TShimDelegate<R, A, B> N
#define DECLARE_DELEGATE_RetVal_ThreeParams(R, N, A, B, C) typedef TShimDelegate<R, A, B, C> N

typedef TShimDelegate<void, const TArray<FString>&, UWorld*> FConsoleCommandWithWorldAndArgsDelegate;
typedef TShimDelegate<void, UWorld*> FConsoleCommandWithWorldDelegate;
/** The game's own console commands by name (da.StorySelfTest ...), for the checks to call. */
inline std::map<std::string, FConsoleCommandWithWorldAndArgsDelegate>& ShimConsole() { static std::map<std::string, FConsoleCommandWithWorldAndArgsDelegate> M; return M; }
struct FAutoConsoleCommandWithWorldAndArgs { FAutoConsoleCommandWithWorldAndArgs(const TCHAR* Name, const TCHAR*, const FConsoleCommandWithWorldAndArgsDelegate& D) { ShimConsole()[Name] = D; } };
struct FAutoConsoleCommandWithWorld { FAutoConsoleCommandWithWorld(const TCHAR* Name, const TCHAR*, const FConsoleCommandWithWorldDelegate& D) { ShimConsole()[Name].BindLambda([D](const TArray<FString>&, UWorld* W) { D.ExecuteIfBound(W); }); } };
class FJsonValueNull : public FJsonValue {};
#define MIN_int32 INT_MIN
#define MAX_int32 INT_MAX
#define MAX_uint32 UINT_MAX
template <class F> struct TShimAtExit { F Do; ~TShimAtExit() { Do(); } };
struct FShimAtExit { template <class F> TShimAtExit<F> operator+(F&& Do) const { return { std::forward<F>(Do) }; } };
#define ON_SCOPE_EXIT const auto SHIM_PASTE(ShimAtExit, __LINE__, _) = FShimAtExit() + [&]()

typedef TShimDelegate<bool, float> FTickerDelegate;
struct FTSTicker
{
	typedef ::FDelegateHandle FDelegateHandle;
	struct FEntry { uint64 Id; FTickerDelegate D; float Delay, Left; };
	std::vector<FEntry> Entries;
	static FTSTicker& GetCoreTicker() { static FTSTicker T; return T; }
	FDelegateHandle AddTicker(const FTickerDelegate& D, float Delay = 0.f) { Entries.push_back({ ShimNextHandle(), D, Delay, Delay }); return { Entries.back().Id }; }
	void RemoveTicker(const FDelegateHandle& H) { Entries.erase(std::remove_if(Entries.begin(), Entries.end(), [H](const FEntry& E) { return E.Id == H.Id; }), Entries.end()); }
	void Tick(float Delta);
};

// ---- collision ----------------------------------------------------------------------------------------------------------
enum ECollisionChannel { ECC_WorldStatic, ECC_WorldDynamic, ECC_Pawn, ECC_Visibility, ECC_Camera, ECC_PhysicsBody, ECC_Vehicle, ECC_Destructible, ECC_MAX = 32 };
enum ECollisionResponse { ECR_Ignore, ECR_Overlap, ECR_Block };
namespace ECollisionEnabled { enum Type { NoCollision, QueryOnly, PhysicsOnly, QueryAndPhysics }; }
enum class ETeleportType : uint8 { None, TeleportPhysics, ResetPhysics };
enum EViewTargetBlendFunction { VTBlend_Linear, VTBlend_Cubic, VTBlend_EaseIn, VTBlend_EaseOut, VTBlend_EaseInOut };
struct FHitResult
{
	bool bBlockingHit = false, bStartPenetrating = false;
	float Time = 1.f, Distance = 0.f, PenetrationDepth = 0.f;
	FVector Location, ImpactPoint, Normal, ImpactNormal, TraceStart, TraceEnd;
	AActor* HitActor = nullptr;
	UPrimitiveComponent* HitComponent = nullptr;
	int32 ShimItem = -1;                 // the island's item (Tools/worldtest/island.py), or -1 for a pawn
	int32 FaceIndex = -1;
	FName BoneName;
	AActor* GetActor() const { return HitActor; }
	UPrimitiveComponent* GetComponent() const { return HitComponent; }
};
struct FOverlapResult { AActor* A = nullptr; UPrimitiveComponent* C = nullptr; AActor* GetActor() const { return A; } UPrimitiveComponent* GetComponent() const { return C; } };
struct FCollisionQueryParams
{
	std::vector<const AActor*> Ignored;
	bool bTraceComplex = false, bReturnPhysicalMaterial = false;
	FCollisionQueryParams() = default;
	FCollisionQueryParams(int, bool bComplex = false, const AActor* A = nullptr) : bTraceComplex(bComplex) { AddIgnoredActor(A); }
	void AddIgnoredActor(const AActor* A) { if (A) Ignored.push_back(A); }
	bool Ignores(const AActor* A) const { return std::find(Ignored.begin(), Ignored.end(), A) != Ignored.end(); }
	static const FCollisionQueryParams DefaultQueryParam;
};
inline const FCollisionQueryParams FCollisionQueryParams::DefaultQueryParam{};
struct FCollisionResponseParams { static const FCollisionResponseParams DefaultResponseParam; };
inline const FCollisionResponseParams FCollisionResponseParams::DefaultResponseParam{};
struct FCollisionObjectQueryParams
{
	uint32 Bits = 0;
	FCollisionObjectQueryParams() = default;
	FCollisionObjectQueryParams(ECollisionChannel C) { AddObjectTypesToQuery(C); }
	void AddObjectTypesToQuery(ECollisionChannel C) { Bits |= 1u << C; }
	bool Has(ECollisionChannel C) const { return Bits >> C & 1; }
};
struct FCollisionShape
{
	enum { Line, Box, Sphere, Capsule } Type = Line;
	FVector Half;
	float Radius = 0.f, HalfHeight = 0.f;
	static FCollisionShape MakeSphere(float R) { FCollisionShape S; S.Type = Sphere; S.Radius = S.HalfHeight = R; return S; }
	static FCollisionShape MakeCapsule(float R, float H) { FCollisionShape S; S.Type = Capsule; S.Radius = R; S.HalfHeight = H; return S; }
	static FCollisionShape MakeBox(const FVector& H) { FCollisionShape S; S.Type = Box; S.Half = H; return S; }
	float GetCapsuleRadius() const { return Radius; }
	float GetCapsuleHalfHeight() const { return HalfHeight; }
};
struct UCollisionProfile
{
	static inline const FName NoCollision_ProfileName = "NoCollision", BlockAll_ProfileName = "BlockAll", BlockAllDynamic_ProfileName = "BlockAllDynamic", Pawn_ProfileName = "Pawn";
};

// ---- assets -------------------------------------------------------------------------------------------------------------
enum ELoadFlags { LOAD_None = 0, LOAD_NoWarn = 1, LOAD_Quiet = 2 };
/** What the game asked for by path; Python compares it with what the importer makes. */
inline std::set<std::string>& ShimAsked() { static std::set<std::string> S; return S; }
template <class T> T* LoadObject(UObject*, const TCHAR* Path, const TCHAR* = nullptr, uint32 = 0) { return Cast<T>(ShimAsset(Path, T::StaticClass())); }
template <class T> T* FindObject(UObject*, const TCHAR* Path) { return LoadObject<T>(nullptr, Path); }
inline UObject* StaticLoadObject(UClass* C, UObject*, const TCHAR* Path, const TCHAR* = nullptr, uint32 = 0) { return ShimAsset(Path, C); }
struct ConstructorHelpers
{
	template <class T> struct FObjectFinder { T* Object; explicit FObjectFinder(const TCHAR* Path) : Object(LoadObject<T>(nullptr, Path)) {} bool Succeeded() const { return Object != nullptr; } };
	template <class T> struct FObjectFinderOptional { T* Object; explicit FObjectFinderOptional(const TCHAR* Path) : Object(LoadObject<T>(nullptr, Path)) {} T* Get() const { return Object; } bool Succeeded() const { return Object; } };
};
class UMaterialInterface : public UObject { SHIM_CLASS(UMaterialInterface, UObject) };
class UMaterial : public UMaterialInterface { SHIM_CLASS(UMaterial, UMaterialInterface) };
/** What the game asked of the engine since the count was last read: the work a frame costs, whatever machine it runs on. */
struct FShimWork { long long ActorTicks = 0, ComponentTicks = 0, Rays = 0, Sweeps = 0, Overlaps = 0, Moves = 0, SunTurns = 0, LightChanges = 0, InstanceUploads = 0, MaterialWrites = 0; };
inline FShimWork GWork;
class UMaterialInstanceDynamic : public UMaterialInterface
{
	SHIM_CLASS(UMaterialInstanceDynamic, UMaterialInterface)
	std::map<std::string, float> Scalars;
	std::map<std::string, FLinearColor> Vectors;
	static UMaterialInstanceDynamic* Create(UMaterialInterface*, UObject* Outer, const FName& = FName()) { return ShimMake<UMaterialInstanceDynamic>(Outer, FString()); }
	void SetScalarParameterValue(const FName& N, float V);
	void SetVectorParameterValue(const FName& N, const FLinearColor& V);
	void SetTextureParameterValue(const FName&, UObject*) {}
};
class UMaterialParameterCollection : public UObject
{
	SHIM_CLASS(UMaterialParameterCollection, UObject)
	std::map<std::string, FLinearColor> Values;
};
struct UKismetMaterialLibrary
{
	static void SetScalarParameterValue(const UObject*, UMaterialParameterCollection* C, const FName& N, float V) { ++GWork.MaterialWrites; if (C) C->Values[*N] = FLinearColor(V, 0, 0, 0); }
	static void SetVectorParameterValue(const UObject*, UMaterialParameterCollection* C, const FName& N, const FLinearColor& V) { ++GWork.MaterialWrites; if (C) C->Values[*N] = V; }
};
class UTexture : public UObject { SHIM_CLASS(UTexture, UObject) };
class UTexture2D : public UTexture { SHIM_CLASS(UTexture2D, UTexture) };
class UFont : public UObject { SHIM_CLASS(UFont, UObject) };
class UStaticMesh : public UObject
{
	SHIM_CLASS(UStaticMesh, UObject)
	FBox Box = FBox(FVector(-50, -50, -50), FVector(50, 50, 50));      // (the engine's basic shapes)
	FBox GetBoundingBox() const { return Box; }
	FBoxSphereBounds GetBounds() const { return { Box.GetCenter(), Box.GetExtent(), Box.GetExtent().Size() }; }
};
class USkeletalMesh : public UObject { SHIM_CLASS(USkeletalMesh, UObject) };
class UAnimSequence : public UObject { SHIM_CLASS(UAnimSequence, UObject) };
class USoundBase : public UObject { SHIM_CLASS(USoundBase, UObject) float Duration = 10.f; float GetDuration() const { return Duration; } float VolumeMultiplier = 1.f; };
class USoundWave : public USoundBase { SHIM_CLASS(USoundWave, USoundBase) bool bLooping = false; };
class USoundClass : public UObject { SHIM_CLASS(USoundClass, UObject) };
class USoundMix : public UObject { SHIM_CLASS(USoundMix, UObject) };
class UBlueprintFunctionLibrary : public UObject { SHIM_CLASS(UBlueprintFunctionLibrary, UObject) };
class UDataAsset : public UObject { SHIM_CLASS(UDataAsset, UObject) };
class UDeveloperSettings : public UObject { SHIM_CLASS(UDeveloperSettings, UObject) };

// ---- components ---------------------------------------------------------------------------------------------------------
inline void UMaterialInstanceDynamic::SetScalarParameterValue(const FName& N, float V) { ++GWork.MaterialWrites; Scalars[*N] = V; }
inline void UMaterialInstanceDynamic::SetVectorParameterValue(const FName& N, const FLinearColor& V) { ++GWork.MaterialWrites; Vectors[*N] = V; }
enum ELevelTick { LEVELTICK_All };
namespace EEndPlayReason { enum Type { Destroyed, LevelTransition, EndPlayInEditor, RemovedFromWorld, Quit }; }
enum ETickingGroup { TG_PrePhysics, TG_StartPhysics, TG_DuringPhysics, TG_EndPhysics, TG_PostPhysics, TG_PostUpdateWork, TG_LastDemotable };
struct FTickFunction { bool bCanEverTick = false, bStartWithTickEnabled = true, bShimOn = true, bTickEvenWhenPaused = false; float TickInterval = 0.f, ShimLeft = 0.f; ETickingGroup TickGroup = TG_PrePhysics; void UpdateTickIntervalAndCoolDown(float S) { TickInterval = S; ShimLeft = 0.f; } };
struct FActorTickFunction : FTickFunction {};
struct FActorComponentTickFunction : FTickFunction {};
class UActorComponent : public UObject
{
	SHIM_CLASS(UActorComponent, UObject)
	FActorComponentTickFunction PrimaryComponentTick;
	AActor* ShimOwner = nullptr;
	bool bShimBegun = false, bShimRegistered = false, bAutoActivate = false, bWantsInitializeComponent = false, bIsEditorOnly = false;
	AActor* GetOwner() const { return ShimOwner; }
	template <class T> T* GetOwner() const { return Cast<T>((UObject*)ShimOwner); }
	virtual void BeginPlay() { bShimBegun = true; }
	virtual void EndPlay(const EEndPlayReason::Type) {}
	virtual void TickComponent(float, ELevelTick, FActorComponentTickFunction*) {}
	virtual void InitializeComponent() {}
	virtual void OnRegister() {}
	virtual void OnUnregister() {}
	virtual void Activate(bool = false) {}
	virtual void Deactivate() {}
	void SetActive(bool, bool = false) {}
	bool IsActive() const { return true; }
	void SetComponentTickEnabled(bool b) { PrimaryComponentTick.bShimOn = b; }
	bool IsComponentTickEnabled() const { return PrimaryComponentTick.bShimOn; }
	void SetComponentTickInterval(float S) { PrimaryComponentTick.TickInterval = S; }
	void RegisterComponent();
	void RegisterComponentWithWorld(UWorld*) { RegisterComponent(); }
	bool IsRegistered() const { return bShimRegistered; }
	virtual void DestroyComponent(bool = false) { bShimGone = true; }
	bool HasBegunPlay() const { return bShimBegun; }
	void AddTickPrerequisiteActor(AActor*) {}
	void AddTickPrerequisiteComponent(UActorComponent*) {}
	bool ComponentHasTag(const FName& T) const { return ComponentTags.Contains(T); }
	TArray<FName> ComponentTags;
};
namespace EComponentMobility { enum Type { Static, Stationary, Movable }; }
struct FAttachmentTransformRules { bool bKeepWorld; static const FAttachmentTransformRules KeepRelativeTransform, KeepWorldTransform, SnapToTargetNotIncludingScale; };
inline const FAttachmentTransformRules FAttachmentTransformRules::KeepRelativeTransform{ false }, FAttachmentTransformRules::KeepWorldTransform{ true }, FAttachmentTransformRules::SnapToTargetNotIncludingScale{ false };
struct FDetachmentTransformRules { static const FDetachmentTransformRules KeepWorldTransform; };
inline const FDetachmentTransformRules FDetachmentTransformRules::KeepWorldTransform{};
class USceneComponent : public UActorComponent
{
	SHIM_CLASS(USceneComponent, UActorComponent)
	FVector RelLocation, RelScale = FVector(1, 1, 1);
	FQuat RelRotation;
	FRotator RelRotator;                                  // as it was given: an angle of 180 stays 180
	USceneComponent* Parent = nullptr;
	FName ParentSocket;
	std::vector<USceneComponent*> Children;
	bool bVisible = true, bHiddenInGame = false, bAbsoluteRotation = false;
	EComponentMobility::Type Mobility = EComponentMobility::Movable;
	virtual FTransform GetSocketTransform(const FName&) const { return GetComponentTransform(); }
	FVector GetSocketLocation(const FName& N) const { return GetSocketTransform(N).T; }
	FTransform GetRelativeTransform() const { return FTransform(RelRotation, RelLocation, RelScale); }
	FTransform GetComponentTransform() const
	{
		if (!Parent) return GetRelativeTransform();
		FTransform W = GetRelativeTransform() * (ParentSocket.IsEmpty() ? Parent->GetComponentTransform() : Parent->GetSocketTransform(ParentSocket));
		if (bAbsoluteRotation) W.Q = RelRotation;
		return W;
	}
	FVector GetComponentLocation() const { return GetComponentTransform().T; }
	FRotator GetComponentRotation() const { return Parent ? FRotator(GetComponentTransform().Q) : RelRotator; }
	FQuat GetComponentQuat() const { return GetComponentTransform().Q; }
	FVector GetComponentScale() const { return GetComponentTransform().S; }
	FVector GetForwardVector() const { return GetComponentQuat().GetAxisX(); }
	FVector GetRightVector() const { return GetComponentQuat().GetAxisY(); }
	FVector GetUpVector() const { return GetComponentQuat().GetAxisZ(); }
	FVector GetRelativeLocation() const { return RelLocation; }
	FRotator GetRelativeRotation() const { return RelRotator; }
	FVector GetRelativeScale3D() const { return RelScale; }
	virtual void OnUpdateTransform() {}
	void SetRelativeLocation(const FVector& L, bool = false, FHitResult* = nullptr, ETeleportType = ETeleportType::None) { RelLocation = L; ++GWork.Moves; OnUpdateTransform(); }
	void SetRelativeRotation(const FRotator& R, bool = false, FHitResult* = nullptr, ETeleportType = ETeleportType::None) { RelRotator = R; RelRotation = FQuat(R); ++GWork.Moves; OnUpdateTransform(); }
	void SetRelativeRotation(const FQuat& Q, bool = false, FHitResult* = nullptr, ETeleportType = ETeleportType::None) { RelRotation = Q; RelRotator = FRotator(Q); ++GWork.Moves; OnUpdateTransform(); }
	void SetRelativeScale3D(const FVector& S) { RelScale = S; ++GWork.Moves; OnUpdateTransform(); }
	void SetRelativeLocationAndRotation(const FVector& L, const FRotator& R, bool = false, FHitResult* = nullptr, ETeleportType = ETeleportType::None) { RelLocation = L; SetRelativeRotation(R); }
	void SetRelativeLocationAndRotation(const FVector& L, const FQuat& Q, bool = false, FHitResult* = nullptr, ETeleportType = ETeleportType::None) { RelLocation = L; SetRelativeRotation(Q); }
	void SetRelativeTransform(const FTransform& T) { RelLocation = T.T; RelScale = T.S; SetRelativeRotation(T.Q); }
	void SetWorldTransform(const FTransform& T)
	{
		if (!Parent) { SetRelativeTransform(T); return; }
		const FTransform P = Parent->GetComponentTransform();
		SetRelativeTransform(FTransform(P.Q.Inverse() * T.Q, P.InverseTransformPosition(T.T), T.S));
	}
	void SetWorldLocation(const FVector& L, bool = false, FHitResult* = nullptr, ETeleportType = ETeleportType::None) { SetRelativeLocation(Parent ? Parent->GetComponentTransform().InverseTransformPosition(L) : L); }
	void SetWorldRotation(const FRotator& R, bool = false, FHitResult* = nullptr, ETeleportType = ETeleportType::None) { if (Parent && !bAbsoluteRotation) SetRelativeRotation(Parent->GetComponentQuat().Inverse() * FQuat(R)); else SetRelativeRotation(R); }
	void SetWorldRotation(const FQuat& Q) { SetWorldRotation(FRotator(Q)); }
	void SetWorldLocationAndRotation(const FVector& L, const FRotator& R) { SetWorldLocation(L); SetWorldRotation(R); }
	void SetWorldScale3D(const FVector& S) { RelScale = S; }
	void SetAbsolute(bool, bool bRotation, bool) { bAbsoluteRotation = bRotation; }
	void SetUsingAbsoluteRotation(bool b) { bAbsoluteRotation = b; }
	void AddLocalRotation(const FRotator& R) { SetRelativeRotation(RelRotation * FQuat(R)); }
	void AddLocalRotation(const FQuat& Q) { SetRelativeRotation(RelRotation * Q); }
	void AddRelativeRotation(const FRotator& R) { SetRelativeRotation(RelRotator + R); }
	void SetupAttachment(USceneComponent* P, const FName& Socket = FName()) { DetachFromComponent(FDetachmentTransformRules()); Parent = P; ParentSocket = Socket; if (P) P->Children.push_back(this); }
	bool AttachToComponent(USceneComponent* P, const FAttachmentTransformRules& Rules, const FName& Socket = FName()) { const FTransform W = GetComponentTransform(); SetupAttachment(P, Socket); if (Rules.bKeepWorld) SetWorldTransform(W); return true; }
	void DetachFromComponent(const FDetachmentTransformRules&) { if (Parent) { auto& C = Parent->Children; C.erase(std::remove(C.begin(), C.end(), this), C.end()); } Parent = nullptr; ParentSocket = FName(); }
	USceneComponent* GetAttachParent() const { return Parent; }
	void SetMobility(EComponentMobility::Type M) { Mobility = M; }
	virtual void ShimVisibility(bool) {}
	void SetVisibility(bool b, bool bChildren = false) { if (b != bVisible) ShimVisibility(b); bVisible = b; if (bChildren) for (USceneComponent* C : Children) C->SetVisibility(b, true); }
	void SetHiddenInGame(bool b, bool = false) { bHiddenInGame = b; }
	bool IsVisible() const { return bVisible && !bHiddenInGame; }
	bool GetVisibleFlag() const { return bVisible; }
	void SetComponentToWorld(const FTransform& T) { SetWorldTransform(T); }
	void UpdateComponentToWorld() {}
	void MarkRenderStateDirty() {}
	FVector ComponentVelocity;
	virtual FVector GetComponentVelocity() const { return ComponentVelocity; }
};
struct FComponentBeginOverlapSignature : TShimMulti<UPrimitiveComponent*, AActor*, UPrimitiveComponent*, int32, bool, const FHitResult&> {};
struct FComponentEndOverlapSignature : TShimMulti<UPrimitiveComponent*, AActor*, UPrimitiveComponent*, int32> {};
class UPrimitiveComponent : public USceneComponent
{
	SHIM_CLASS(UPrimitiveComponent, USceneComponent)
	ECollisionEnabled::Type Collision = ECollisionEnabled::QueryAndPhysics;
	FName Profile;
	ECollisionChannel ObjectType = ECC_WorldDynamic;
	std::map<int, ECollisionResponse> Responses;
	ECollisionResponse AllResponses = ECR_Block;
	bool bGenerateOverlaps = false, CastShadow = true, bReceivesDecals = true, bCastDynamicShadow = true, bUseAttachParentBound = false, bRenderCustomDepth = false, bAffectDynamicIndirectLighting = true, bCastStaticShadow = true;
	FBoxSphereBounds Bounds;
	std::map<int, UMaterialInterface*> Materials;
	std::set<AActor*> ShimInside;                         // who overlaps now
	float LDMaxDrawDistance = 0.f, BoundsScale = 1.f;
	FComponentBeginOverlapSignature OnComponentBeginOverlap;
	FComponentEndOverlapSignature OnComponentEndOverlap;
	void SetCollisionEnabled(ECollisionEnabled::Type T) { Collision = T; }
	ECollisionEnabled::Type GetCollisionEnabled() const { return Collision; }
	void SetCollisionProfileName(const FName& N) { Profile = N; if (N == UCollisionProfile::NoCollision_ProfileName) Collision = ECollisionEnabled::NoCollision; }
	void SetCollisionObjectType(ECollisionChannel C) { ObjectType = C; }
	void SetCollisionResponseToAllChannels(ECollisionResponse R) { AllResponses = R; Responses.clear(); }
	void SetCollisionResponseToChannel(ECollisionChannel C, ECollisionResponse R) { Responses[C] = R; }
	ECollisionResponse GetCollisionResponseToChannel(ECollisionChannel C) const { auto It = Responses.find(C); return It == Responses.end() ? AllResponses : It->second; }
	void SetGenerateOverlapEvents(bool b) { bGenerateOverlaps = b; }
	void SetCanEverAffectNavigation(bool) {}
	void SetCastShadow(bool b) { CastShadow = b; }
	void SetMaterial(int32 I, UMaterialInterface* M) { Materials[I] = M; }
	UMaterialInterface* GetMaterial(int32 I) const { auto It = Materials.find(I); return It == Materials.end() ? nullptr : It->second; }
	virtual int32 GetNumMaterials() const { return 1; }
	UMaterialInstanceDynamic* CreateDynamicMaterialInstance(int32 I, UMaterialInterface* M = nullptr) { UMaterialInstanceDynamic* D = UMaterialInstanceDynamic::Create(M, this); Materials[I] = D; return D; }
	void SetRenderCustomDepth(bool b) { bRenderCustomDepth = b; }
	void SetCustomDepthStencilValue(int32) {}
	void SetCullDistance(float V) { LDMaxDrawDistance = V; }
	bool WasRecentlyRendered(float = 0.2f) const;
	void SetSimulatePhysics(bool) {}
	void SetEnableGravity(bool) {}
	void SetScalarParameterValueOnMaterials(const FName&, float) {}
	void SetReceivesDecals(bool) {}
	void SetBoundsScale(float) {}
	void SetTranslucentSortPriority(int32) {}
	void SetCustomPrimitiveDataFloat(int32, float) {}
	bool IsQueryCollisionEnabled() const { return Collision == ECollisionEnabled::QueryOnly || Collision == ECollisionEnabled::QueryAndPhysics; }
	bool IsOverlappingActor(const AActor* A) const { return ShimInside.count(const_cast<AActor*>(A)) != 0; }
};
class UMeshComponent : public UPrimitiveComponent { SHIM_CLASS(UMeshComponent, UPrimitiveComponent) };
class UStaticMeshComponent : public UMeshComponent
{
	SHIM_CLASS(UStaticMeshComponent, UMeshComponent)
	UStaticMesh* Mesh = nullptr;
	bool SetStaticMesh(UStaticMesh* M) { Mesh = M; return true; }
	UStaticMesh* GetStaticMesh() const { return Mesh; }
	void SetForcedLodModel(int32) {}
	void GetLocalBounds(FVector& Min, FVector& Max) const { Min = Mesh ? Mesh->Box.Min : FVector(); Max = Mesh ? Mesh->Box.Max : FVector(); }
};
class UInstancedStaticMeshComponent : public UStaticMeshComponent
{
	SHIM_CLASS(UInstancedStaticMeshComponent, UStaticMeshComponent)
	TArray<FTransform> Instances;
	int32 NumCustomDataFloats = 0;
	std::map<std::pair<int32, int32>, float> Custom;
	void ClearInstances() { Instances.Reset(); }
	int32 AddInstance(const FTransform& T, bool = false) { Instances.Add(T); return Instances.Num() - 1; }
	TArray<int32> AddInstances(const TArray<FTransform>& T, bool, bool = false, bool = true) { for (const FTransform& X : T) Instances.Add(X); return {}; }
	int32 GetInstanceCount() const { return Instances.Num(); }
	void SetCullDistances(int32, int32) {}
	void SetNumCustomDataFloats(int32 N) { NumCustomDataFloats = N; }
	bool SetCustomDataValue(int32 I, int32 J, float V, bool = false) { Custom[{ I, J }] = V; return true; }
	bool UpdateInstanceTransform(int32 I, const FTransform& T, bool = false, bool = false, bool = false) { if (!Instances.IsValidIndex(I)) return false; Instances[I] = T; return true; }
	bool BatchUpdateInstancesTransforms(int32 At, const TArray<FTransform>& T, bool = false, bool = false, bool = false) { GWork.InstanceUploads += T.Num(); for (int32 I = 0; I < T.Num(); ++I) if (Instances.IsValidIndex(At + I)) Instances[At + I] = T[I]; return true; }
	bool GetInstanceTransform(int32 I, FTransform& Out, bool bWorld = false) const { if (!Instances.IsValidIndex(I)) return false; Out = bWorld ? Instances[I] * GetComponentTransform() : Instances[I]; return true; }
};
class UHierarchicalInstancedStaticMeshComponent : public UInstancedStaticMeshComponent { SHIM_CLASS(UHierarchicalInstancedStaticMeshComponent, UInstancedStaticMeshComponent) };
class USkinnedMeshComponent : public UMeshComponent { SHIM_CLASS(USkinnedMeshComponent, UMeshComponent) };
class USkeletalMeshComponent : public USkinnedMeshComponent { SHIM_CLASS(USkeletalMeshComponent, USkinnedMeshComponent) };
class UShapeComponent : public UPrimitiveComponent { SHIM_CLASS(UShapeComponent, UPrimitiveComponent) FColor ShapeColor; void SetLineThickness(float) {} };
class UBoxComponent : public UShapeComponent
{
	SHIM_CLASS(UBoxComponent, UShapeComponent)
	FVector Extent = FVector(32, 32, 32);
	void SetBoxExtent(const FVector& E, bool = true) { Extent = E; }
	void InitBoxExtent(const FVector& E) { Extent = E; }
	FVector GetScaledBoxExtent() const { return Extent * GetComponentScale(); }
	FVector GetUnscaledBoxExtent() const { return Extent; }
};
class USphereComponent : public UShapeComponent { SHIM_CLASS(USphereComponent, UShapeComponent) float Radius = 32.f; void SetSphereRadius(float R, bool = true) { Radius = R; } void InitSphereRadius(float R) { Radius = R; } float GetScaledSphereRadius() const { return Radius; } };
class UCapsuleComponent : public UShapeComponent
{
	SHIM_CLASS(UCapsuleComponent, UShapeComponent)
	float Radius = 34.f, HalfHeight = 88.f;
	void InitCapsuleSize(float R, float H) { Radius = R; HalfHeight = std::max(R, H); }
	void SetCapsuleSize(float R, float H, bool = true) { InitCapsuleSize(R, H); }
	float GetScaledCapsuleRadius() const { return Radius; }
	float GetScaledCapsuleHalfHeight() const { return HalfHeight; }
	float GetUnscaledCapsuleRadius() const { return Radius; }
	float GetUnscaledCapsuleHalfHeight() const { return HalfHeight; }
};
class UBillboardComponent : public UPrimitiveComponent { SHIM_CLASS(UBillboardComponent, UPrimitiveComponent) bool bIsScreenSizeScaled = false; void SetSprite(UTexture2D*) {} };
class UTextRenderComponent : public UPrimitiveComponent { SHIM_CLASS(UTextRenderComponent, UPrimitiveComponent) };
class UArrowComponent : public UPrimitiveComponent { SHIM_CLASS(UArrowComponent, UPrimitiveComponent) };
enum class ELightUnits : uint8 { Unitless, Candelas, Lumens, EV, Nits };
class ULightComponentBase : public USceneComponent
{
	SHIM_CLASS(ULightComponentBase, USceneComponent)
	float Intensity = 3.14159f, IndirectLightingIntensity = 1.f, VolumetricScatteringIntensity = 1.f;
	bool CastShadows = true;
	void ShimVisibility(bool) override { ++GWork.LightChanges; }
	FLinearColor Colour = FLinearColor(1, 1, 1);
	void SetIntensity(float V) { if (V != Intensity) ++GWork.LightChanges; Intensity = V; }
	void SetCastShadows(bool b) { CastShadows = b; }
	void SetCastVolumetricShadow(bool) {}
	void SetVolumetricScatteringIntensity(float V) { VolumetricScatteringIntensity = V; }
	void SetIndirectLightingIntensity(float V) { IndirectLightingIntensity = V; }
	void SetLightColor(const FLinearColor& C, bool = true) { Colour = C; }
	FLinearColor GetLightColor() const { return Colour; }
	void SetAffectReflection(bool) {}
};
class ULightComponent : public ULightComponentBase
{
	SHIM_CLASS(ULightComponent, ULightComponentBase)
	float Temperature = 6500.f, MaxDrawDistance = 0.f, MaxDistanceFadeRange = 0.f;
	bool bUseTemperature = false;
	void SetTemperature(float V) { Temperature = V; }
	void SetUseTemperature(bool b) { bUseTemperature = b; }
	void SetSpecularScale(float) {}
};
class ULocalLightComponent : public ULightComponent
{
	SHIM_CLASS(ULocalLightComponent, ULightComponent)
	float AttenuationRadius = 1000.f;
	void SetAttenuationRadius(float V) { AttenuationRadius = V; }
	void SetIntensityUnits(ELightUnits) {}
};
class UPointLightComponent : public ULocalLightComponent { SHIM_CLASS(UPointLightComponent, ULocalLightComponent) void SetSourceRadius(float) {} bool bUseInverseSquaredFalloff = true; void SetUseInverseSquaredFalloff(bool) {} void SetLightFalloffExponent(float) {} };
class USpotLightComponent : public UPointLightComponent
{
	SHIM_CLASS(USpotLightComponent, UPointLightComponent)
	float InnerConeAngle = 0.f, OuterConeAngle = 44.f;
	void SetInnerConeAngle(float V) { InnerConeAngle = V; }
	void SetOuterConeAngle(float V) { OuterConeAngle = V; }
};
class UDirectionalLightComponent : public ULightComponent { SHIM_CLASS(UDirectionalLightComponent, ULightComponent) void OnUpdateTransform() override { ++GWork.SunTurns; } void SetAtmosphereSunLight(bool) {} void SetAtmosphereSunLightIndex(int32) {} void SetEnableLightShaftOcclusion(bool) {} void SetEnableLightShaftBloom(bool) {} void SetBloomScale(float) {} void SetShadowAmount(float) {} };
class USkyLightComponent : public ULightComponentBase { SHIM_CLASS(USkyLightComponent, ULightComponentBase) void RecaptureSky() {} void SetLowerHemisphereColor(const FLinearColor&) {} };
class UExponentialHeightFogComponent : public USceneComponent
{
	SHIM_CLASS(UExponentialHeightFogComponent, USceneComponent)
	float FogDensity = 0.02f, FogHeightFalloff = 0.2f, FogMaxOpacity = 1.f, StartDistance = 0.f;
	void SetFogDensity(float V) { FogDensity = V; }
	void SetFogHeightFalloff(float V) { FogHeightFalloff = V; }
	void SetFogMaxOpacity(float V) { FogMaxOpacity = V; }
	void SetStartDistance(float V) { StartDistance = V; }
	void SetFogInscatteringColor(const FLinearColor&) {}
	void SetDirectionalInscatteringColor(const FLinearColor&) {}
	void SetVolumetricFogScatteringDistribution(float) {}
	void SetVolumetricFogExtinctionScale(float) {}
	void SetVolumetricFogDistance(float) {}
	void SetVolumetricFogAlbedo(const FColor&) {}
	void SetVolumetricFogEmissive(const FLinearColor&) {}
	void SetVolumetricFog(bool) {}
	void SetSecondFogDensity(float) {}
};
class USkyAtmosphereComponent : public USceneComponent
{
	SHIM_CLASS(USkyAtmosphereComponent, USceneComponent)
	FLinearColor SkyLuminanceFactor;
	void SetSkyLuminanceFactor(const FLinearColor& C) { SkyLuminanceFactor = C; }
	void SetRayleighScatteringScale(float) {}
	void SetMieScatteringScale(float) {}
	void SetAerialPespectiveViewDistanceScale(float) {}
};
namespace EAttenuationShape { enum Type { Sphere, Capsule, Box, Cone }; }
struct FSoundAttenuationSettings { bool bAttenuate = false, bSpatialize = false; EAttenuationShape::Type AttenuationShape = EAttenuationShape::Sphere; FVector AttenuationShapeExtents; float FalloffDistance = 0.f; };
class UAudioComponent : public USceneComponent
{
	SHIM_CLASS(UAudioComponent, USceneComponent)
	USoundBase* Sound = nullptr;
	bool bAllowSpatialization = false, bOverrideAttenuation = false, bIsUISound = false, bPlaying = false, bAutoDestroy = false, bStopWhenOwnerDestroyed = false, bIgnoreForFlushing = false, bIsMusic = false;
	FSoundAttenuationSettings AttenuationOverrides;
	float Volume = 1.f, Pitch = 1.f, StartedAt = 0.f, VolumeMultiplier = 1.f;
	USoundClass* SoundClassOverride = nullptr;
	TShimMulti<> OnAudioFinished;
	void SetSound(USoundBase* S) { Sound = S; }
	void SetVolumeMultiplier(float V) { Volume = V; }
	void SetPitchMultiplier(float V) { Pitch = V; }
	void SetFloatParameter(const FName&, float) {}
	void Play(float From = 0.f) { bPlaying = Sound != nullptr; StartedAt = From; }
	void Stop() { bPlaying = false; }
	void FadeIn(float, float V = 1.f, float = 0.f) { bPlaying = true; Volume = V; }
	void FadeOut(float, float) { bPlaying = false; }
	void AdjustVolume(float, float V) { Volume = V; }
	void SetPaused(bool) {}
	void SetUISound(bool b) { bIsUISound = b; }
	bool IsPlaying() const { return bPlaying; }
	void SetLowPassFilterEnabled(bool) {}
	void SetLowPassFilterFrequency(float) {}
};
struct FAudioDeviceHandle { bool IsValid() const { return false; } explicit operator bool() const { return false; } };
namespace ESPMode { enum Shim { ThreadSafe, NotThreadSafe }; }
typedef std::shared_ptr<void> ISoundGeneratorPtr;
struct FSoundGeneratorInitParams { float SampleRate = 48000.f; int32 NumChannels = 1; int32 AudioMixerNumOutputFrames = 1024; };
class USynthComponent : public USceneComponent
{
	SHIM_CLASS(USynthComponent, USceneComponent)
	USynthComponent() = default;
	USynthComponent(const FObjectInitializer&) {}
	int32 NumChannels = 1;
	bool bAllowSpatialization = false, bOverrideAttenuation = false, bIsUISound = false;
	FSoundAttenuationSettings AttenuationOverrides;
	virtual bool Init(int32&) { return true; }
	virtual ISoundGeneratorPtr CreateSoundGenerator(const FSoundGeneratorInitParams&) { return nullptr; }
	void Start() {}
	void Stop() {}
	void SetVolumeMultiplier(float) {}
	bool IsPlaying() const { return false; }
};
struct FMinimalViewInfo { FVector Location; FRotator Rotation; float FOV = 90.f; };
class UCameraComponent : public USceneComponent
{
	SHIM_CLASS(UCameraComponent, USceneComponent)
	bool bUsePawnControlRotation = false;
	float FieldOfView = 90.f;
	void SetFieldOfView(float V) { FieldOfView = V; }
	void GetCameraView(float, FMinimalViewInfo& Out) const { const FTransform T = GetComponentTransform(); Out.Location = T.T; Out.Rotation = FRotator(T.Q); Out.FOV = FieldOfView; }
};
class USpringArmComponent : public USceneComponent
{
	SHIM_CLASS(USpringArmComponent, USceneComponent)
	USpringArmComponent() { PrimaryComponentTick.bCanEverTick = true; }
	float TargetArmLength = 300.f, ProbeSize = 12.f, CameraLagSpeed = 10.f, CameraRotationLagSpeed = 10.f, CameraLagMaxDistance = 0.f;
	FVector SocketOffset, TargetOffset;
	bool bDoCollisionTest = true, bUsePawnControlRotation = false, bEnableCameraLag = false, bEnableCameraRotationLag = false, bInheritPitch = true, bInheritYaw = true, bInheritRoll = true, bShimPrimed = false, bShimBlocked = false;
	FVector PreviousLocation, ShimEye;
	FRotator ShimRotation;
	static inline const FName SocketName = "SpringEndpoint";
	virtual void TickComponent(float Delta, ELevelTick, FActorComponentTickFunction*) override;
	virtual FTransform GetSocketTransform(const FName& N) const override { return N == SocketName ? FTransform(ShimRotation, ShimEye) : GetComponentTransform(); }
};

// ---- movement -----------------------------------------------------------------------------------------------------------
template <class E> struct TEnumAsByte { E V{}; TEnumAsByte() = default; TEnumAsByte(E In) : V(In) {} operator E() const { return V; } E GetValue() const { return V; } };
enum EMovementMode { MOVE_None, MOVE_Walking, MOVE_NavWalking, MOVE_Falling, MOVE_Swimming, MOVE_Flying, MOVE_Custom, MOVE_MAX };
struct FFindFloorResult { bool bBlockingHit = false, bWalkableFloor = false; float FloorDist = 0.f; FHitResult HitResult; bool IsWalkableFloor() const { return bBlockingHit && bWalkableFloor; } };
class UMovementComponent : public UActorComponent
{
	SHIM_CLASS(UMovementComponent, UActorComponent)
	FVector Velocity;
	virtual void StopMovementImmediately() { Velocity = FVector::ZeroVector; }
	virtual bool IsMovingOnGround() const { return false; }
	virtual bool IsFalling() const { return false; }
};
class UPawnMovementComponent : public UMovementComponent { SHIM_CLASS(UPawnMovementComponent, UMovementComponent) };
/**
 * The engine's velocities, braking, turning and jump; of its collision only what decides where a pawn can go: the capsule
 * above the step height is pushed out of walls, the feet follow the floor under the middle of the capsule, a floor steeper
 * than the limit or higher than a step stops it, and past an edge it falls.
 */
class UCharacterMovementComponent : public UPawnMovementComponent
{
	SHIM_CLASS(UCharacterMovementComponent, UPawnMovementComponent)
	UCharacterMovementComponent() { PrimaryComponentTick.bCanEverTick = true; }
	bool bOrientRotationToMovement = false, bUseControllerDesiredRotation = false, bUseSeparateBrakingFriction = false, bMaintainHorizontalGroundVelocity = true, bConstrainToPlane = false, bCanWalkOffLedges = true, bRunPhysicsWithNoController = false, bAlwaysCheckFloor = true;
	FRotator RotationRate = FRotator(0, 360, 0);
	float MaxWalkSpeed = 600.f, MinAnalogWalkSpeed = 0.f, MaxAcceleration = 2048.f, JumpZVelocity = 420.f, AirControl = 0.05f, BrakingDecelerationWalking = 2048.f,
		BrakingFriction = 0.f, BrakingFrictionFactor = 2.f, BrakingDecelerationFalling = 0.f, BrakingDecelerationFlying = 0.f, MaxStepHeight = 45.f, MaxFlySpeed = 600.f, GroundFriction = 8.f,
		FallingLateralFriction = 0.f, GravityScale = 1.f, WalkableFloorAngle = 44.765f, WalkableFloorZ = 0.71f, MaxSwimSpeed = 300.f, MaxWalkSpeedCrouched = 300.f, Mass = 100.f;
	TEnumAsByte<EMovementMode> MovementMode{ MOVE_Walking };
	FFindFloorResult CurrentFloor;
	FVector Acceleration, LastInput;
	bool bShimJump = false;
	int32 ShimBumps = 0;                                  // how many steps were held up by a wall
	void SetWalkableFloorAngle(float A) { WalkableFloorAngle = A; WalkableFloorZ = std::cos(FMath::DegreesToRadians(A)); }
	float GetWalkableFloorAngle() const { return WalkableFloorAngle; }
	void SetMovementMode(EMovementMode M, uint8 = 0) { MovementMode = M; if (M != MOVE_Walking) CurrentFloor = FFindFloorResult(); }
	virtual bool IsMovingOnGround() const override { return MovementMode == MOVE_Walking; }
	virtual bool IsFalling() const override { return MovementMode == MOVE_Falling; }
	bool IsFlying() const { return MovementMode == MOVE_Flying; }
	bool IsSwimming() const { return MovementMode == MOVE_Swimming; }
	bool IsWalking() const { return IsMovingOnGround(); }
	void DisableMovement() { MovementMode = MOVE_None; }
	FVector GetCurrentAcceleration() const { return Acceleration; }
	FVector GetLastInputVector() const { return LastInput; }
	float GetMaxSpeed() const { return MovementMode == MOVE_Flying ? MaxFlySpeed : MaxWalkSpeed; }
	float GetGravityZ() const { return -980.f * GravityScale; }
	void CalcVelocity(float Delta, float Friction, float Braking);
	void FindFloor(const FVector& At, FFindFloorResult& Out) const;
	virtual void TickComponent(float Delta, ELevelTick, FActorComponentTickFunction*) override;
};

// ---- actors -------------------------------------------------------------------------------------------------------------
class UInputComponent;
class ULevel : public UObject { SHIM_CLASS(ULevel, UObject) };
class AActor : public UObject
{
	SHIM_CLASS(AActor, UObject)
	FActorTickFunction PrimaryActorTick;
	TObjectPtr<USceneComponent> RootComponent;
	std::vector<UActorComponent*> Components;
	TArray<FName> Tags;
	AActor* Owner = nullptr;
	APawn* Instigator = nullptr;
	bool bHidden = false, bBegun = false, bConstructed = false, bReplicates = false, bNetLoadOnClient = true, bAllowTickBeforeBeginPlay = false, bEnableCollision = true;
	float ShimBirth = 0.f, ShimLife = 0.f, CustomTimeDilation = 1.f;
	int32 ShimRow = -1;                                   // number of the actor in the level Python handed over
	virtual void BeginPlay();                             // (begins the components first)
	virtual void EndPlay(const EEndPlayReason::Type) {}
	virtual void Tick(float) {}
	virtual void OnConstruction(const FTransform&) {}
	virtual void PostInitializeComponents() {}
	virtual void Destroyed() {}
	void FinishSpawning(const FTransform& T, bool = false);
	void ShimBegin();
	bool Destroy(bool = false, bool = true);
	void SetLifeSpan(float S) { ShimLife = S; }
	bool HasActorBegunPlay() const { return bBegun; }
	bool IsActorBeingDestroyed() const { return bShimGone; }
	bool IsPendingKillPending() const { return bShimGone; }
	USceneComponent* GetRootComponent() const { return RootComponent; }
	bool SetRootComponent(USceneComponent* C) { RootComponent = C; return true; }
	FVector GetActorLocation() const { return RootComponent ? RootComponent->GetComponentLocation() : FVector(); }
	FRotator GetActorRotation() const { return RootComponent ? RootComponent->GetComponentRotation() : FRotator(); }
	FQuat GetActorQuat() const { return RootComponent ? RootComponent->GetComponentQuat() : FQuat(); }
	FVector GetActorScale3D() const { return RootComponent ? RootComponent->GetComponentScale() : FVector(1, 1, 1); }
	FTransform GetActorTransform() const { return RootComponent ? RootComponent->GetComponentTransform() : FTransform(); }
	FTransform GetTransform() const { return GetActorTransform(); }
	FVector GetActorForwardVector() const { return GetActorQuat().GetAxisX(); }
	FVector GetActorRightVector() const { return GetActorQuat().GetAxisY(); }
	FVector GetActorUpVector() const { return GetActorQuat().GetAxisZ(); }
	bool SetActorLocation(const FVector& L, bool = false, FHitResult* = nullptr, ETeleportType = ETeleportType::None);
	bool SetActorRotation(const FRotator& R, ETeleportType = ETeleportType::None) { if (RootComponent) RootComponent->SetWorldRotation(R); return true; }
	bool SetActorRotation(const FQuat& Q, ETeleportType = ETeleportType::None) { return SetActorRotation(FRotator(Q)); }
	bool SetActorLocationAndRotation(const FVector& L, const FRotator& R, bool b = false, FHitResult* H = nullptr, ETeleportType T = ETeleportType::None) { SetActorRotation(R); return SetActorLocation(L, b, H, T); }
	bool SetActorLocationAndRotation(const FVector& L, const FQuat& R, bool b = false, FHitResult* H = nullptr, ETeleportType T = ETeleportType::None) { return SetActorLocationAndRotation(L, FRotator(R), b, H, T); }
	bool SetActorTransform(const FTransform& T, bool b = false, FHitResult* H = nullptr, ETeleportType P = ETeleportType::None) { SetActorScale3D(T.S); return SetActorLocationAndRotation(T.T, T.Q, b, H, P); }
	void SetActorRelativeLocation(const FVector& L) { SetActorLocation(L); }
	void SetActorScale3D(const FVector& S) { if (RootComponent) RootComponent->SetRelativeScale3D(S); }
	bool TeleportTo(const FVector& L, const FRotator& R, bool = false, bool = false) { return SetActorLocationAndRotation(L, R); }
	void AddActorWorldOffset(const FVector& D) { SetActorLocation(GetActorLocation() + D); }
	virtual FVector GetVelocity() const { return FVector(); }
	void SetActorHiddenInGame(bool b) { bHidden = b; }
	bool IsHidden() const { return bHidden; }
	void SetActorEnableCollision(bool b) { bEnableCollision = b; }
	bool GetActorEnableCollision() const { return bEnableCollision; }
	void SetActorTickEnabled(bool b) { PrimaryActorTick.bShimOn = b; }
	bool IsActorTickEnabled() const { return PrimaryActorTick.bShimOn; }
	void SetActorTickInterval(float S) { PrimaryActorTick.TickInterval = S; }
	void SetOwner(AActor* A) { Owner = A; }
	AActor* GetOwner() const { return Owner; }
	template <class T> T* GetOwner() const { return Cast<T>(Owner); }
	APawn* GetInstigator() const { return Instigator; }
	bool ActorHasTag(const FName& T) const { return Tags.Contains(T); }
	template <class T> T* FindComponentByClass() const { for (UActorComponent* C : Components) if (T* X = Cast<T>(C)) return X; return nullptr; }
	template <class T> T* GetComponentByClass() const { return FindComponentByClass<T>(); }
	template <class T> void GetComponents(TArray<T*>& Out) const { Out.Reset(); for (UActorComponent* C : Components) if (T* X = Cast<T>(C)) Out.Add(X); }
	void GetComponents(TArray<UActorComponent*>& Out) const { Out.Reset(); for (UActorComponent* C : Components) Out.Add(C); }
	class UGameInstance* GetGameInstance() const;
	struct FTimerManager& GetWorldTimerManager() const;
	float GetGameTimeSinceCreation() const;
	double GetDistanceTo(const AActor* A) const { return FVector::Dist(GetActorLocation(), A->GetActorLocation()); }
	void GetActorBounds(bool, FVector& O, FVector& E) const { O = GetActorLocation(); E = FVector(50, 50, 50); }
	void EnableInput(APlayerController*) {}
	void DisableInput(APlayerController*) {}
	virtual void CalcCamera(float Delta, FMinimalViewInfo& Out);
	bool AttachToActor(AActor* P, const FAttachmentTransformRules& R) { return RootComponent && RootComponent->AttachToComponent(P->GetRootComponent(), R); }
	bool AttachToComponent(USceneComponent* P, const FAttachmentTransformRules& R, const FName& S = FName()) { return RootComponent && RootComponent->AttachToComponent(P, R, S); }
	void AddTickPrerequisiteActor(AActor*) {}
	void SetReplicates(bool) {}
	void ForceNetUpdate() {}
	ULevel* GetLevel() const { return nullptr; }
};
template <class T> T* UObject::CreateDefaultSubobject(const TCHAR* Name, bool)
{
	T* C = ShimMake<T>(this, Name);
	if (AActor* A = Cast<AActor>(this)) { C->ShimOwner = A; A->Components.push_back(C); }
	else if (UActorComponent* P = Cast<UActorComponent>(this)) { C->ShimOwner = P->ShimOwner; if (P->ShimOwner) P->ShimOwner->Components.push_back(C); }
	return C;
}
template <class T> T* NewObject(UObject* Outer, UClass* Class, const FName& Name, int)
{
	T* O = ShimMake<T>(Outer, Name, Class);
	if constexpr (std::is_base_of_v<UActorComponent, T>)
	{
		UActorComponent* P = Cast<UActorComponent>(Outer);
		O->ShimOwner = P ? P->ShimOwner : Cast<AActor>(Outer);
		if (O->ShimOwner) O->ShimOwner->Components.push_back(O);
	}
	return O;
}
template <class T> T* NewObject(UObject* Outer, const FName& Name, int) { return NewObject<T>(Outer, T::StaticClass(), Name); }
class AInfo : public AActor { SHIM_CLASS(AInfo, AActor) };
class APlayerStart : public AActor { SHIM_CLASS(APlayerStart, AActor) APlayerStart() { RootComponent = CreateDefaultSubobject<USceneComponent>("Root"); } };
template <class C> class TShimLight : public AActor
{
public:
	C* Light;
	TShimLight() { Light = CreateDefaultSubobject<C>("Light"); RootComponent = Light; }
	C* GetLightComponent() const { return Light; }
	C* GetComponent() const { return Light; }
};
class ALight : public AActor
{
	SHIM_CLASS(ALight, AActor)
	ULightComponent* Light = nullptr;
	ULightComponent* GetLightComponent() const { return Light; }
	void SetLightBrightness(float V) { Light->SetIntensity(V); }
	template <class T> void ShimLight() { T* L = CreateDefaultSubobject<T>("Light"); Light = L; RootComponent = L; }
};
class ADirectionalLight : public ALight { SHIM_CLASS(ADirectionalLight, ALight) ADirectionalLight() { ShimLight<UDirectionalLightComponent>(); } UDirectionalLightComponent* GetComponent() const { return Cast<UDirectionalLightComponent>(Light); } };
class APointLight : public ALight { SHIM_CLASS(APointLight, ALight) APointLight() { ShimLight<UPointLightComponent>(); } };
class ASpotLight : public ALight { SHIM_CLASS(ASpotLight, ALight) ASpotLight() { ShimLight<USpotLightComponent>(); } };
class ARectLight : public ALight { SHIM_CLASS(ARectLight, ALight) ARectLight() { ShimLight<UPointLightComponent>(); } };
class ASkyLight : public TShimLight<USkyLightComponent> { SHIM_CLASS(ASkyLight, AActor) };
class AExponentialHeightFog : public TShimLight<UExponentialHeightFogComponent> { SHIM_CLASS(AExponentialHeightFog, AActor) };
class ASkyAtmosphere : public TShimLight<USkyAtmosphereComponent> { SHIM_CLASS(ASkyAtmosphere, AActor) };
class APostProcessVolume : public AActor { SHIM_CLASS(APostProcessVolume, AActor) };
class ACameraActor : public AActor { SHIM_CLASS(ACameraActor, AActor) UCameraComponent* Camera; ACameraActor() { Camera = CreateDefaultSubobject<UCameraComponent>("Camera"); RootComponent = Camera; } UCameraComponent* GetCameraComponent() const { return Camera; } };

enum class EAutoPossessAI : uint8 { Disabled, PlacedInWorld, Spawned, PlacedInWorldOrSpawned };
class APawn : public AActor
{
	SHIM_CLASS(APawn, AActor)
	AController* Controller = nullptr;
	TSubclassOf<AController> AIControllerClass;
	EAutoPossessAI AutoPossessAI = EAutoPossessAI::PlacedInWorld;
	bool bUseControllerRotationPitch = false, bUseControllerRotationYaw = true, bUseControllerRotationRoll = false;
	float BaseEyeHeight = 64.f;
	FVector PendingInput, LastInput;
	UInputComponent* InputComponent = nullptr;
	AController* GetController() const { return Controller; }
	template <class T> T* GetController() const { return Cast<T>((UObject*)Controller); }
	bool IsPlayerControlled() const;
	bool IsLocallyControlled() const { return IsPlayerControlled(); }
	FRotator GetControlRotation() const;
	void AddMovementInput(FVector Dir, float Scale = 1.f, bool = false) { PendingInput += Dir * Scale; }
	FVector ConsumeMovementInputVector() { LastInput = PendingInput; PendingInput = FVector(); return LastInput; }
	FVector GetLastMovementInputVector() const { return LastInput; }
	FVector GetPendingMovementInputVector() const { return PendingInput; }
	void AddControllerYawInput(float V);
	void AddControllerPitchInput(float V);
	virtual UPawnMovementComponent* GetMovementComponent() const { return nullptr; }
	virtual void SetupPlayerInputComponent(UInputComponent*) {}
	virtual void PawnClientRestart();
	virtual void PossessedBy(AController* C) { Controller = C; }
	virtual void UnPossessed() { Controller = nullptr; }
	virtual FVector GetPawnViewLocation() const { return GetActorLocation() + FVector(0, 0, BaseEyeHeight); }
	virtual FVector GetVelocity() const override { return GetMovementComponent() ? GetMovementComponent()->Velocity : FVector(); }
};
class ACharacter : public APawn
{
	SHIM_CLASS(ACharacter, APawn)
	UCapsuleComponent* Capsule;
	UCharacterMovementComponent* Movement;
	USkeletalMeshComponent* Mesh;
	bool bPressedJump = false;
	int32 ShimLandings = 0;
	ACharacter()
	{
		Capsule = CreateDefaultSubobject<UCapsuleComponent>("CollisionCylinder");
		Capsule->ObjectType = ECC_Pawn;
		Capsule->bGenerateOverlaps = true;
		RootComponent = Capsule;
		Mesh = CreateDefaultSubobject<USkeletalMeshComponent>("CharacterMesh0");
		Mesh->SetupAttachment(Capsule);
		Movement = CreateDefaultSubobject<UCharacterMovementComponent>("CharMoveComp");
	}
	UCapsuleComponent* GetCapsuleComponent() const { return Capsule; }
	UCharacterMovementComponent* GetCharacterMovement() const { return Movement; }
	template <class T> T* GetCharacterMovement() const { return Cast<T>(Movement); }
	USkeletalMeshComponent* GetMesh() const { return Mesh; }
	virtual UPawnMovementComponent* GetMovementComponent() const override { return Movement; }
	void Jump() { bPressedJump = true; }
	void StopJumping() { bPressedJump = false; }
	void LaunchCharacter(FVector V, bool, bool) { Movement->Velocity = V; Movement->SetMovementMode(MOVE_Falling); }
	virtual void Landed(const FHitResult&) { ++ShimLandings; }
	bool CanJump() const { return Movement->IsMovingOnGround(); }
};
class AController : public AActor
{
	SHIM_CLASS(AController, AActor)
	APawn* Pawn = nullptr;
	FRotator ControlRotation;
	APawn* GetPawn() const { return Pawn; }
	template <class T> T* GetPawn() const { return Cast<T>(Pawn); }
	ACharacter* GetCharacter() const { return Cast<ACharacter>(Pawn); }
	FRotator GetControlRotation() const { return ControlRotation; }
	virtual void SetControlRotation(const FRotator& R) { ControlRotation = R; }
	virtual void Possess(APawn* P) { UnPossess(); Pawn = P; if (P) { ControlRotation = P->GetActorRotation(); P->PossessedBy(this); } }
	virtual void UnPossess() { if (Pawn) Pawn->UnPossessed(); Pawn = nullptr; }
	void SetIgnoreMoveInput(bool) {}
	void SetIgnoreLookInput(bool) {}
	void ResetIgnoreMoveInput() {}
	void ResetIgnoreLookInput() {}
	void StopMovement() {}
};
class AAIController : public AController { SHIM_CLASS(AAIController, AController) };
class APlayerCameraManager : public AActor
{
	SHIM_CLASS(APlayerCameraManager, AActor)
	float FadeAmount = 0.f, FadeFrom = 0.f, FadeTo = 0.f, FadeSeconds = 0.f, FadeLeft = 0.f;
	bool bFading = false, bHold = false;
	FMinimalViewInfo View;
	void StartCameraFade(float From, float To, float Seconds, const FLinearColor&, bool = false, bool bKeep = false) { FadeFrom = FadeAmount = From; FadeTo = To; FadeSeconds = FadeLeft = Seconds; bFading = true; bHold = bKeep; }
	void StopCameraFade() { bFading = false; FadeAmount = 0.f; }
	void SetManualCameraFade(float A, const FLinearColor&, bool) { bFading = false; FadeAmount = A; }
	FVector GetCameraLocation() const { return View.Location; }
	FRotator GetCameraRotation() const { return View.Rotation; }
	float GetFOVAngle() const { return View.FOV; }
	void ShimUpdate(float Delta);
	float ViewPitchMin = -89.9f, ViewPitchMax = 89.9f;
};
class AHUD : public AActor
{
	SHIM_CLASS(AHUD, AActor)
	APlayerController* PlayerOwner = nullptr;
	bool bShowHUD = true;
	APlayerController* GetOwningPlayerController() const { return PlayerOwner; }
	virtual void DrawHUD() {}
};
struct FKey { const char* Name = ""; bool operator==(const FKey& O) const { return !std::strcmp(Name, O.Name); } };
struct EKeys
{
#define SHIM_KEY(N) static inline const FKey N{ #N };
	SHIM_KEY(W) SHIM_KEY(A) SHIM_KEY(S) SHIM_KEY(D) SHIM_KEY(Z) SHIM_KEY(Q) SHIM_KEY(E) SHIM_KEY(M) SHIM_KEY(J) SHIM_KEY(F) SHIM_KEY(V) SHIM_KEY(H) SHIM_KEY(T) SHIM_KEY(N) SHIM_KEY(F1) SHIM_KEY(Tab)
	SHIM_KEY(SpaceBar) SHIM_KEY(LeftShift) SHIM_KEY(LeftControl) SHIM_KEY(RightBracket) SHIM_KEY(LeftBracket) SHIM_KEY(Mouse2D) SHIM_KEY(MouseWheelAxis) SHIM_KEY(Gamepad_Left2D) SHIM_KEY(Gamepad_Right2D)
	SHIM_KEY(Gamepad_FaceButton_Bottom) SHIM_KEY(Gamepad_FaceButton_Left) SHIM_KEY(Gamepad_FaceButton_Top) SHIM_KEY(Gamepad_FaceButton_Right) SHIM_KEY(Gamepad_LeftThumbstick) SHIM_KEY(Gamepad_Special_Right) SHIM_KEY(Escape) SHIM_KEY(Enter)
#undef SHIM_KEY
};
enum class EInputActionValueType : uint8 { Boolean, Axis1D, Axis2D, Axis3D };
enum class ETriggerEvent : uint8 { None, Triggered, Started, Ongoing, Canceled, Completed };
struct FInputActionValue
{
	FVector2D V;
	FInputActionValue() = default;
	FInputActionValue(double X, double Y = 0) : V(X, Y) {}
	template <class T> T Get() const { if constexpr (std::is_same_v<T, FVector2D>) return V; else if constexpr (std::is_same_v<T, bool>) return V.X != 0; else return (T)V.X; }
};
class UInputAction : public UObject { SHIM_CLASS(UInputAction, UObject) EInputActionValueType ValueType = EInputActionValueType::Boolean; };
class UInputMappingContext : public UObject { SHIM_CLASS(UInputMappingContext, UObject) std::vector<std::pair<UInputAction*, FKey>> Keys; void MapKey(UInputAction* A, const FKey& K) { Keys.push_back({ A, K }); } };
class UInputComponent : public UActorComponent { SHIM_CLASS(UInputComponent, UActorComponent) };
class UEnhancedInputComponent : public UInputComponent
{
	SHIM_CLASS(UEnhancedInputComponent, UInputComponent)
	struct FBinding { UInputAction* Action; ETriggerEvent Event; std::function<void(const FInputActionValue&)> Call; };
	std::vector<FBinding> Bindings;
	template <class U, class F> void BindAction(UInputAction* A, ETriggerEvent E, U* O, F Fn) { Bindings.push_back({ A, E, [O, Fn](const FInputActionValue& V) { (O->*Fn)(V); } }); }
	int32 Fire(const FString& Action, ETriggerEvent E, const FInputActionValue& V) { int32 N = 0; for (const FBinding& B : std::vector<FBinding>(Bindings)) if (B.Action && B.Event == E && B.Action->GetName() == Action) { B.Call(V); ++N; } return N; }
};
class UEnhancedInputLocalPlayerSubsystem : public UObject { SHIM_CLASS(UEnhancedInputLocalPlayerSubsystem, UObject) std::set<UInputMappingContext*> Contexts; void AddMappingContext(UInputMappingContext* C, int32) { Contexts.insert(C); } void RemoveMappingContext(UInputMappingContext* C) { Contexts.erase(C); } };
class ULocalPlayer : public UObject { SHIM_CLASS(ULocalPlayer, UObject) UEnhancedInputLocalPlayerSubsystem Input; template <class T> T* GetSubsystem() { return Cast<T>(&Input); } };
struct FInputModeGameOnly {};
struct FInputModeUIOnly {};
struct FInputModeGameAndUI { FInputModeGameAndUI& SetHideCursorDuringCapture(bool) { return *this; } };
class APlayerController : public AController
{
	SHIM_CLASS(APlayerController, AController)
	TObjectPtr<APlayerCameraManager> PlayerCameraManager;
	AHUD* MyHUD = nullptr;
	ULocalPlayer Player;
	FRotator RotationInput;
	bool bShowMouseCursor = false, bEnableClickEvents = false;
	AActor* ViewTarget = nullptr;
	ULocalPlayer* GetLocalPlayer() const { return const_cast<ULocalPlayer*>(&Player); }
	AHUD* GetHUD() const { return MyHUD; }
	template <class T> T* GetHUD() const { return Cast<T>(MyHUD); }
	void AddYawInput(float V) { RotationInput.Yaw += V; }
	void AddPitchInput(float V) { RotationInput.Pitch += V; }
	template <class M> void SetInputMode(const M&) {}
	void GetPlayerViewPoint(FVector& L, FRotator& R) const { L = PlayerCameraManager->View.Location; R = PlayerCameraManager->View.Rotation; }
	void SetViewTarget(AActor* A) { ViewTarget = A; }
	void SetViewTargetWithBlend(AActor* A, float = 0, int = 0, float = 0, bool = false) { ViewTarget = A; }
	AActor* GetViewTarget() const { return ViewTarget ? ViewTarget : Pawn; }
	bool IsLocalController() const { return true; }
	bool IsInputKeyDown(const FKey&) const { return false; }
	bool WasInputKeyJustPressed(const FKey&) const { return false; }
	FString ConsoleCommand(const FString&) { return FString(); }
	bool SetPause(bool) { return true; }
	virtual void Tick(float Delta) override;
	virtual void Possess(APawn* P) override;
};
inline bool APawn::IsPlayerControlled() const { return Cast<APlayerController>((UObject*)Controller) != nullptr; }
inline FRotator APawn::GetControlRotation() const { return Controller ? Controller->GetControlRotation() : FRotator(); }
inline void APawn::AddControllerYawInput(float V) { if (APlayerController* P = Cast<APlayerController>((UObject*)Controller)) P->AddYawInput(V); }
inline void APawn::AddControllerPitchInput(float V) { if (APlayerController* P = Cast<APlayerController>((UObject*)Controller)) P->AddPitchInput(V); }

// ---- the world ----------------------------------------------------------------------------------------------------------
struct FTimerHandle { uint64 Id = 0; bool IsValid() const { return Id != 0; } void Invalidate() { Id = 0; } };
typedef TShimDelegate<void> FTimerDelegate;
struct FTimerManager
{
	struct FTimer { uint64 Id; FTimerDelegate D; double At; float Rate; bool bLoop; };
	std::vector<FTimer> Timers;
	double Now = 0;
	void SetTimer(FTimerHandle& H, const FTimerDelegate& D, float Rate, bool bLoop = false, float First = -1.f)
	{
		ClearTimer(H);
		if (Rate <= 0.f) return;
		H.Id = ShimNextHandle();
		Timers.push_back({ H.Id, D, Now + (First >= 0.f ? First : Rate), Rate, bLoop });
	}
	template <class U, class C> void SetTimer(FTimerHandle& H, U* O, void (C::*Fn)(), float Rate, bool bLoop = false, float First = -1.f) { SetTimer(H, FTimerDelegate::CreateUObject(O, Fn), Rate, bLoop, First); }
	template <class F> void SetTimerForNextTick(F Fn) { Timers.push_back({ ShimNextHandle(), FTimerDelegate::CreateLambda(Fn), Now, 0.f, false }); }
	template <class U, class C> void SetTimerForNextTick(U* O, void (C::*Fn)()) { Timers.push_back({ ShimNextHandle(), FTimerDelegate::CreateUObject(O, Fn), Now, 0.f, false }); }
	void ClearTimer(FTimerHandle& H) { if (H.Id) Timers.erase(std::remove_if(Timers.begin(), Timers.end(), [&](const FTimer& T) { return T.Id == H.Id; }), Timers.end()); H.Id = 0; }
	void ClearAllTimersForObject(const void* O) { Timers.erase(std::remove_if(Timers.begin(), Timers.end(), [&](const FTimer& T) { return T.D.Object == O; }), Timers.end()); }
	bool IsTimerActive(const FTimerHandle& H) const { for (const FTimer& T : Timers) if (T.Id == H.Id) return true; return false; }
	float GetTimerRemaining(const FTimerHandle& H) const { for (const FTimer& T : Timers) if (T.Id == H.Id) return (float)(T.At - Now); return -1.f; }
	void Tick(float Delta);
};
enum class ESpawnActorCollisionHandlingMethod : uint8 { Undefined, AlwaysSpawn, AdjustIfPossibleButAlwaysSpawn, AdjustIfPossibleButDontSpawnIfColliding, DontSpawnIfColliding };
struct FActorSpawnParameters { FName Name; AActor* Owner = nullptr; APawn* Instigator = nullptr; ESpawnActorCollisionHandlingMethod SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::Undefined; bool bDeferConstruction = false; int ObjectFlags = 0; };
class FSubsystemCollectionBase { public: template <class T> T* InitializeDependency(); template <class T> T* InitializeDependency(UClass*) { return InitializeDependency<T>(); } UObject* InitializeDependency(UClass*); class UGameInstance* Game = nullptr; UWorld* World = nullptr; };
class USubsystem : public UObject { SHIM_CLASS(USubsystem, UObject) virtual bool ShouldCreateSubsystem(UObject*) const { return true; } virtual void Initialize(FSubsystemCollectionBase&) {} virtual void Deinitialize() {} };
class UGameInstanceSubsystem : public USubsystem { SHIM_CLASS(UGameInstanceSubsystem, USubsystem) class UGameInstance* GetGameInstance() const; };
struct FTickableGameObject { virtual ~FTickableGameObject() = default; virtual bool IsTickable() const { return true; } virtual bool IsTickableWhenPaused() const { return false; } };
class UWorldSubsystem : public USubsystem { SHIM_CLASS(UWorldSubsystem, USubsystem) virtual void OnWorldBeginPlay(UWorld&) {} virtual bool DoesSupportWorldType(int) const { return true; } UWorld& GetWorldRef() const { return *GWorld; } };
class UTickableWorldSubsystem : public UWorldSubsystem, public FTickableGameObject { SHIM_CLASS(UTickableWorldSubsystem, UWorldSubsystem) virtual void Tick(float) {} virtual TStatId GetStatId() const { return TStatId(); } };
namespace EWorldType { enum Type { None, Game, Editor, PIE }; }
class UGameInstance : public UObject
{
	SHIM_CLASS(UGameInstance, UObject)
	std::map<UClass*, USubsystem*> Subsystems;
	template <class T> T* GetSubsystem() const { auto It = Subsystems.find(T::StaticClass()); return It == Subsystems.end() ? nullptr : static_cast<T*>(It->second); }
	template <class T> static T* GetSubsystem(const UGameInstance* G) { return G ? G->GetSubsystem<T>() : nullptr; }
	APlayerController* GetFirstLocalPlayerController() const;
};
class UWorld : public UObject
{
	SHIM_CLASS(UWorld, UObject)
	std::vector<AActor*> Actors;
	std::vector<APawn*> Pawns;
	std::vector<UPrimitiveComponent*> Triggers;           // boxes and spheres that report who enters them
	std::map<UClass*, USubsystem*> Subsystems;
	FTimerManager Timers;
	UGameInstance* Game = nullptr;
	APlayerController* PlayerController = nullptr;
	double Seconds = 0;
	float Delta = 1.f / 60.f;
	bool bBegun = false;
	int WorldType = EWorldType::Game;
	long long Queries = 0;
	virtual UWorld* GetWorld() const override { return const_cast<UWorld*>(this); }
	bool HasBegunPlay() const { return bBegun; }
	bool IsGameWorld() const { return true; }
	bool IsPaused() const { return false; }
	float GetTimeSeconds() const { return (float)Seconds; }
	float GetRealTimeSeconds() const { return (float)Seconds; }
	float GetUnpausedTimeSeconds() const { return (float)Seconds; }
	float GetDeltaSeconds() const { return Delta; }
	UGameInstance* GetGameInstance() const { return Game; }
	template <class T> T* GetGameInstance() const { return Cast<T>(Game); }
	template <class T> T* GetSubsystem() const { auto It = Subsystems.find(T::StaticClass()); return It == Subsystems.end() ? nullptr : static_cast<T*>(It->second); }
	FTimerManager& GetTimerManager() const { return const_cast<UWorld*>(this)->Timers; }
	APlayerController* GetFirstPlayerController() const { return PlayerController; }
	FAudioDeviceHandle GetAudioDevice() const { return {}; }
	FString GetMapName() const { return "DuelAcademyIsland"; }

	AActor* ShimSpawn(UClass* C, const FTransform& T, const FActorSpawnParameters& P);
	template <class T> T* SpawnActor(UClass* C, const FTransform& X, const FActorSpawnParameters& P = {}) { return Cast<T>(ShimSpawn(C, X, P)); }
	template <class T> T* SpawnActor(UClass* C, const FVector& L, const FRotator& R, const FActorSpawnParameters& P = {}) { return SpawnActor<T>(C, FTransform(R, L), P); }
	template <class T> T* SpawnActor(const FVector& L, const FRotator& R, const FActorSpawnParameters& P = {}) { return SpawnActor<T>(T::StaticClass(), FTransform(R, L), P); }
	template <class T> T* SpawnActor(const FActorSpawnParameters& P = {}) { return SpawnActor<T>(T::StaticClass(), FTransform(), P); }
	template <class T> T* SpawnActorDeferred(UClass* C, const FTransform& X, AActor* Owner = nullptr, APawn* I = nullptr, ESpawnActorCollisionHandlingMethod H = ESpawnActorCollisionHandlingMethod::Undefined)
	{
		FActorSpawnParameters P;
		P.Owner = Owner; P.Instigator = I; P.SpawnCollisionHandlingOverride = H; P.bDeferConstruction = true;
		return SpawnActor<T>(C, X, P);
	}
	bool DestroyActor(AActor* A) { return A && A->Destroy(); }

	// Mask bits are those of Tools/worldtest/island.py.
	static uint32 MaskOf(ECollisionChannel C);
	static uint32 MaskOf(const FCollisionObjectQueryParams& P);
	bool Ray(FHitResult& Hit, const FVector& A, const FVector& B, uint32 Mask) const;
	/** The island's surface nearest to the upright segment Centre +- Half, within Reach. */
	bool Nearest(const FVector& Centre, double Half, double Reach, uint32 Mask, double& Distance, FVector& OnSegment, FVector& OnSurface, int32& Item) const;
	/** A sphere or an upright capsule moved from A to B, stopping where it touches: it advances by its distance to everything,
	 *  and where it already touches, by a centimetre as long as it does not press on. */
	bool Sweep(FHitResult& Hit, const FVector& A, const FVector& B, const FCollisionShape& S, uint32 Mask) const;
	/** Push a capsule out of what it is in. bFlat: sideways only. Returns how far it was moved. */
	double Resolve(FVector& Centre, double Radius, double HalfHeight, uint32 Mask, bool bFlat) const;

	bool LineTraceSingleByChannel(FHitResult& Hit, const FVector& A, const FVector& B, ECollisionChannel C, const FCollisionQueryParams& P = {}, const FCollisionResponseParams& = {}) const { return Ray(Hit, A, B, MaskOf(C)); }
	bool LineTraceSingleByObjectType(FHitResult& Hit, const FVector& A, const FVector& B, const FCollisionObjectQueryParams& O, const FCollisionQueryParams& P = {}) const { return Ray(Hit, A, B, MaskOf(O)); }
	bool LineTraceTestByChannel(const FVector& A, const FVector& B, ECollisionChannel C, const FCollisionQueryParams& P = {}) const { FHitResult H; return Ray(H, A, B, MaskOf(C)); }
	bool LineTraceMultiByChannel(TArray<FHitResult>& Out, const FVector& A, const FVector& B, ECollisionChannel C, const FCollisionQueryParams& P = {}) const { Out.Reset(); FHitResult H; if (!Ray(H, A, B, MaskOf(C))) return false; Out.Add(H); return true; }
	bool SweepSingleByChannel(FHitResult& Hit, const FVector& A, const FVector& B, const FQuat&, ECollisionChannel C, const FCollisionShape& S, const FCollisionQueryParams& P = {}) const { return Sweep(Hit, A, B, S, MaskOf(C)); }
	bool SweepSingleByObjectType(FHitResult& Hit, const FVector& A, const FVector& B, const FQuat&, const FCollisionObjectQueryParams& O, const FCollisionShape& S, const FCollisionQueryParams& P = {}) const { return Sweep(Hit, A, B, S, MaskOf(O)); }
	bool SweepTestByObjectType(const FVector& A, const FVector& B, const FQuat&, const FCollisionObjectQueryParams& O, const FCollisionShape& S, const FCollisionQueryParams& P = {}) const { FHitResult H; return Sweep(H, A, B, S, MaskOf(O)); }
	bool SweepTestByChannel(const FVector& A, const FVector& B, const FQuat&, ECollisionChannel C, const FCollisionShape& S, const FCollisionQueryParams& P = {}) const { FHitResult H; return Sweep(H, A, B, S, MaskOf(C)); }
	bool OverlapMultiByObjectType(TArray<FOverlapResult>& Out, const FVector& At, const FQuat&, const FCollisionObjectQueryParams& O, const FCollisionShape& S, const FCollisionQueryParams& P = {}) const;
	bool OverlapAnyTestByObjectType(const FVector& At, const FQuat&, const FCollisionObjectQueryParams& O, const FCollisionShape& S, const FCollisionQueryParams& P = {}) const;
	bool OverlapBlockingTestByChannel(const FVector& At, const FQuat&, ECollisionChannel C, const FCollisionShape& S, const FCollisionQueryParams& P = {}) const;
	void UpdateOverlaps(AActor* Pawn);

	void ShimBeginPlay();
	void ShimTick(float Delta);
};
template <class T> class TActorIterator
{
	std::vector<T*> Found;
	size_t At = 0;
	void Skip() { while (At < Found.size() && Found[At]->bShimGone) ++At; }
public:
	explicit TActorIterator(const UWorld* W, UClass* = nullptr) { if (W) for (AActor* A : W->Actors) if (!A->bShimGone) if (T* X = dynamic_cast<T*>(A)) Found.push_back(X); }
	explicit operator bool() const { return At < Found.size(); }
	TActorIterator& operator++() { ++At; Skip(); return *this; }
	T* operator*() const { return Found[At]; }
	T* operator->() const { return Found[At]; }
};
template <class T> struct TActorRange { std::vector<T*> F; explicit TActorRange(const UWorld* W) { for (TActorIterator<T> It(W); It; ++It) F.push_back(*It); } auto begin() { return F.begin(); } auto end() { return F.end(); } };
typedef TActorIterator<AActor> FActorIterator;
inline FTimerManager& AActor::GetWorldTimerManager() const { return GWorld->Timers; }
inline UGameInstance* AActor::GetGameInstance() const { return GWorld ? GWorld->Game : nullptr; }
inline float AActor::GetGameTimeSinceCreation() const { return GWorld->GetTimeSeconds() - ShimBirth; }
inline UGameInstance* UGameInstanceSubsystem::GetGameInstance() const { return GWorld ? GWorld->Game : nullptr; }
inline APlayerController* UGameInstance::GetFirstLocalPlayerController() const { return GWorld ? GWorld->PlayerController : nullptr; }
struct FWorldDelegates { static inline TShimMulti<UWorld*, bool, bool> OnWorldCleanup; };
struct FCoreDelegates { static inline TShimMulti<> OnEndFrame, OnBeginFrame, OnPreExit; };

class USaveGame : public UObject { SHIM_CLASS(USaveGame, UObject) };
/** Played sounds, newest last: name, volume. */
inline std::vector<std::pair<std::string, float>>& ShimSounds() { static std::vector<std::pair<std::string, float>> S; return S; }
struct UGameplayStatics
{
	static APawn* GetPlayerPawn(const UObject*, int32) { return GWorld && GWorld->PlayerController ? GWorld->PlayerController->GetPawn() : nullptr; }
	static APlayerController* GetPlayerController(const UObject*, int32) { return GWorld ? GWorld->PlayerController : nullptr; }
	static ACharacter* GetPlayerCharacter(const UObject* O, int32 I) { return Cast<ACharacter>(GetPlayerPawn(O, I)); }
	static APlayerCameraManager* GetPlayerCameraManager(const UObject*, int32) { return GWorld && GWorld->PlayerController ? GWorld->PlayerController->PlayerCameraManager.Get() : nullptr; }
	static UGameInstance* GetGameInstance(const UObject*) { return GWorld ? GWorld->Game : nullptr; }
	static void PlaySound2D(const UObject*, USoundBase* S, float V = 1.f, float = 1.f, float = 0.f, void* = nullptr, const AActor* = nullptr, bool = true) { if (S) ShimSounds().push_back({ *S->GetName(), V }); }
	static void PlaySoundAtLocation(const UObject*, USoundBase* S, const FVector&, float V = 1.f) { if (S) ShimSounds().push_back({ *S->GetName(), V }); }
	static AActor* GetActorOfClass(const UObject*, UClass* C) { for (AActor* A : GWorld->Actors) if (!A->bShimGone && A->IsA(C)) return A; return nullptr; }
	static void GetAllActorsOfClass(const UObject*, UClass* C, TArray<AActor*>& Out) { Out.Reset(); for (AActor* A : GWorld->Actors) if (!A->bShimGone && A->IsA(C)) Out.Add(A); }
	static float GetTimeSeconds(const UObject*) { return GWorld->GetTimeSeconds(); }
	static UAudioComponent* CreateSound2D(const UObject*, USoundBase* S, float V = 1.f, float = 1.f, float = 0.f, void* = nullptr, bool = false, bool = true) { UAudioComponent* C = NewObject<UAudioComponent>(); C->Sound = S; C->Volume = V; return C; }
	static UAudioComponent* SpawnSound2D(const UObject* O, USoundBase* S, float V = 1.f, float P = 1.f, float T = 0.f, void* = nullptr, bool = false, bool = true) { UAudioComponent* C = CreateSound2D(O, S, V, P, T); C->Play(T); return C; }
	/** The bytes are the shim's own; what is around them (trailer, checksum, copies) is the game's. */
	static bool SaveGameToMemory(USaveGame* S, TArray<uint8>& Out);
	static USaveGame* LoadGameFromMemory(const TArray<uint8>& In);
	static bool SaveGameToSlot(USaveGame*, const FString&, int32) { return false; }
	static USaveGame* LoadGameFromSlot(const FString&, int32) { return nullptr; }
	static bool DoesSaveGameExist(const FString&, int32) { return false; }
	static bool DeleteGameInSlot(const FString&, int32) { return false; }
	static USaveGame* CreateSaveGameObject(UClass* C) { return ShimMake<USaveGame>(nullptr, FString(), C); }
};
struct FScreenshotRequest { static void RequestScreenshot(const FString&, bool, bool) {} };
struct FApp { static bool IsUnattended() { return true; } static bool CanEverRender() { return false; } };
struct FBase64
{
	static bool Decode(const FString& In, TArray<uint8>& Out);
	static FString Encode(const TArray<uint8>& In);
};
template <class T> bool TShimValue<TObjectPtr<T>>::Set(TObjectPtr<T>& Out, const FJsonValue& V)
{
	const std::string S = *V.AsString();
	Out = nullptr;
	if (S.empty()) return true;
	if (S[0] != '@') { Out = Cast<T>(ShimAsset(S, T::StaticClass())); return Out != nullptr; }
	for (AActor* A : GWorld->Actors) if (*A->GetName() == S.substr(1)) if (T* X = dynamic_cast<T*>(A)) { Out = X; return true; }
	return false;
}
template <class T> T* TSoftObjectPtr<T>::LoadSynchronous() const { return LoadObject<T>(nullptr, *Path); }
inline UObject* FSoftObjectPath::TryLoad() const { return ShimAsset(*Path, UObject::StaticClass()); }
template <class T> T* FSubsystemCollectionBase::InitializeDependency() { return Cast<T>(InitializeDependency(T::StaticClass())); }
