// Just enough of Unreal's Core and Json modules to compile the duel engine outside the editor.
//
// The rules engine (DADuelEngine, DAEffectRuntime, DADuelistAI, DACardRecords, DAPuzzleRuntime and their
// self-tests) only uses containers, strings, JSON and FRandomStream, so a small stand-in is enough to run
// the shipped C++ unchanged with g++/clang++.  What matters is that the *semantics* match UE:
//
//   * FString ==, <, TMap/TSet<FString> keys, Contains() and StartsWith() ignore case; Equals() does not;
//   * TMap/TSet iterate in insertion order;
//   * TArray checks its indices, and Sort() on an array of pointers dereferences them;
//   * FRandomStream is UE's LCG, so a seed produces the same shuffle here and in the game.
#pragma once

#include <algorithm>
#include <cctype>
#include <chrono>
#include <climits>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <functional>
#include <initializer_list>
#include <limits>
#include <memory>
#include <string>
#include <type_traits>
#include <unordered_map>
#include <utility>
#include <vector>

typedef char TCHAR;
typedef int8_t int8;
typedef uint8_t uint8;
typedef int16_t int16;
typedef uint16_t uint16;
typedef int32_t int32;
typedef uint32_t uint32;
typedef long long int64;
typedef unsigned long long uint64;

#define TEXT(x) x
#define INDEX_NONE (-1)
#define PI 3.14159265f
#define KINDA_SMALL_NUMBER (1.e-4f)
#define SMALL_NUMBER (1.e-8f)
#define UE_ARRAY_COUNT(a) ((int32)(sizeof(a) / sizeof((a)[0])))
#define FORCEINLINE inline
#define DUELACADEMYISLAND_API
#define UCLASS(...)
#define USTRUCT(...)
#define UENUM(...)
#define UINTERFACE(...)
#define UPROPERTY(...)
#define UFUNCTION(...)
#define UMETA(...)
#define GENERATED_BODY()
#define ensure(x) (!!(x))
#define check(x) do { if (!(x)) ShimFatal("check(" #x ")", __FILE__, __LINE__); } while (0)
#define checkf(x, ...) check(x)

[[noreturn]] inline void ShimFatal(const char* What, const char* File, int Line)
{
	std::fprintf(stderr, "FATAL %s at %s:%d\n", What, File, Line);
	std::abort();
}

/** The editor's behaviour is off, as in a packaged game, until a check asks for it. */
inline bool GIsEditor = false;
inline bool IsInGameThread() { return true; }

// ---- small templates ------------------------------------------------------------------------------------

template <class T> constexpr std::remove_reference_t<T>&& MoveTemp(T&& V) { return static_cast<std::remove_reference_t<T>&&>(V); }
template <class T> constexpr T&& Forward(std::remove_reference_t<T>& V) { return static_cast<T&&>(V); }
template <class T> void Swap(T& A, T& B) { std::swap(A, B); }

template <class T> struct TNumericLimits
{
	static constexpr T Max() { return std::numeric_limits<T>::max(); }
	static constexpr T Min() { return std::numeric_limits<T>::min(); }
	static constexpr T Lowest() { return std::numeric_limits<T>::lowest(); }
};

template <class Sig> class TFunction : public std::function<Sig>
{
public:
	using std::function<Sig>::function;
	TFunction() = default;
	TFunction(std::nullptr_t) {}
	void Reset() { static_cast<std::function<Sig>&>(*this) = nullptr; }
	bool IsSet() const { return static_cast<bool>(*this); }
};

template <class Sig> class TFunctionRef;
template <class R, class... A> class TFunctionRef<R(A...)>
{
	void* Obj;
	R (*Call)(void*, A...);
public:
	template <class F, class = std::enable_if_t<!std::is_same_v<std::decay_t<F>, TFunctionRef>>>
	TFunctionRef(F&& Fn)
		: Obj((void*)std::addressof(Fn))
		, Call([](void* P, A... Args) -> R { return (*static_cast<std::remove_reference_t<F>*>(P))(std::forward<A>(Args)...); })
	{
	}
	R operator()(A... Args) const { return Call(Obj, std::forward<A>(Args)...); }
};

struct FMath
{
	template <class T, class U> static auto Max(T A, U B) { using C = std::common_type_t<T, U>; return (C)A > (C)B ? (C)A : (C)B; }
	template <class T, class U> static auto Min(T A, U B) { using C = std::common_type_t<T, U>; return (C)A < (C)B ? (C)A : (C)B; }
	template <class T> static T Max3(T A, T B, T C) { return Max(Max(A, B), C); }
	template <class T, class U, class V> static T Clamp(T X, U A, V B) { return X < (T)A ? (T)A : (X > (T)B ? (T)B : X); }
	template <class T> static T Abs(T A) { return A < 0 ? -A : A; }
	static int32 RoundToInt(double V) { return (int32)std::floor(V + 0.5); }
	static int32 FloorToInt(double V) { return (int32)std::floor(V); }
	static int32 CeilToInt(double V) { return (int32)std::ceil(V); }
	static int32 TruncToInt(double V) { return (int32)V; }
	static double FloorToDouble(double V) { return std::floor(V); }
	static bool IsFinite(double V) { return std::isfinite(V); }
	static bool IsNearlyEqual(double A, double B, double E = 1.e-6) { return std::fabs(A - B) <= E; }
	static int32 DivideAndRoundUp(int32 A, int32 B) { return (A + B - 1) / B; }
	template <class T, class U> static T Lerp(T A, T B, U T1) { return (T)(A + (B - A) * T1); }
	static int32 RandRange(int32 A, int32 B) { return A + std::rand() % (B - A + 1); }
	static float FRand() { return (float)std::rand() / (float)RAND_MAX; }
	static float Sin(float V) { return std::sin(V); }
	static float Cos(float V) { return std::cos(V); }
	static float Pow(float A, float B) { return std::pow(A, B); }
	static float Fmod(float A, float B) { return std::fmod(A, B); }
	static float FInterpTo(float Now, float Target, float Delta, float Speed)
	{
		if (Speed <= 0.f || std::fabs(Target - Now) < 1.e-4f) return Target;
		return Now + (Target - Now) * Clamp(Delta * Speed, 0.f, 1.f);
	}
	static float InterpEaseIn(float A, float B, float T, float E) { return Lerp(A, B, Pow(T, E)); }
	static float InterpEaseOut(float A, float B, float T, float E) { return Lerp(A, B, 1.f - Pow(1.f - T, E)); }
};

/** UE's FRandomStream linear congruential generator, bit for bit. */
struct FRandomStream
{
	explicit FRandomStream(int32 InSeed = 0) : InitialSeed(InSeed), Seed(InSeed) {}
	void Initialize(int32 InSeed) { InitialSeed = InSeed; Seed = InSeed; }
	int32 GetInitialSeed() const { return InitialSeed; }
	int32 GetCurrentSeed() const { return Seed; }
	void Reset() const { Seed = InitialSeed; }
	float GetFraction() const
	{
		Mutate();
		const uint32 Bits = 0x3F800000U | ((uint32)Seed >> 9);
		float Out;
		std::memcpy(&Out, &Bits, 4);
		return Out - 1.0f;
	}
	float FRand() const { return GetFraction(); }
	uint32 GetUnsignedInt() const { Mutate(); return (uint32)Seed; }
	int32 RandHelper(int32 A) const { return A > 0 ? FMath::Min(FMath::TruncToInt(GetFraction() * (float)A), A - 1) : 0; }
	int32 RandRange(int32 Min, int32 Max) const { return Min + RandHelper(Max - Min + 1); }
	float FRandRange(float Min, float Max) const { return Min + (Max - Min) * FRand(); }
private:
	void Mutate() const { Seed = (int32)((uint32)Seed * 196314165U + 907633515U); }
	int32 InitialSeed;
	mutable int32 Seed;
};

// ---- FString --------------------------------------------------------------------------------------------

namespace ESearchCase { enum Type { CaseSensitive, IgnoreCase }; }
namespace ESearchDir { enum Type { FromStart, FromEnd }; }

template <class T> class TArray;

inline int ShimLower(char C) { return (C >= 'A' && C <= 'Z') ? C + 32 : (unsigned char)C; }

struct FCString
{
	static int32 Atoi(const TCHAR* S) { return (int32)std::atoi(S); }
	static float Atof(const TCHAR* S) { return (float)std::atof(S); }
	static int32 Strlen(const TCHAR* S) { return (int32)std::strlen(S); }
	static int32 Stricmp(const TCHAR* A, const TCHAR* B)
	{
		while (*A && ShimLower(*A) == ShimLower(*B)) { ++A; ++B; }
		return ShimLower(*A) - ShimLower(*B);
	}
	static int32 Strcmp(const TCHAR* A, const TCHAR* B) { return std::strcmp(A, B); }
};

struct FChar
{
	static bool IsDigit(TCHAR C) { return C >= '0' && C <= '9'; }
	static bool IsAlpha(TCHAR C) { return std::isalpha((unsigned char)C) != 0; }
	static bool IsAlnum(TCHAR C) { return IsDigit(C) || IsAlpha(C); }
	static bool IsWhitespace(TCHAR C) { return std::isspace((unsigned char)C) != 0; }
	static TCHAR ToLower(TCHAR C) { return (TCHAR)ShimLower(C); }
};

class FString
{
public:
	std::string S;

	FString() = default;
	FString(const TCHAR* In) : S(In ? In : "") {}
	FString(int32 Count, const TCHAR* In) : S(In, In + Count) {}
	explicit FString(std::string In) : S(std::move(In)) {}

	/** Equal but for case; tried exactly first, because most strings that are equal are equal to the letter. */
	static bool SameLetters(const TCHAR* A, const TCHAR* B, size_t N)
	{
		if (std::memcmp(A, B, N) == 0) return true;
		for (size_t I = 0; I < N; ++I) if (ShimLower(A[I]) != ShimLower(B[I])) return false;
		return true;
	}

	const TCHAR* operator*() const { return S.c_str(); }
	int32 Len() const { return (int32)S.size(); }
	bool IsEmpty() const { return S.empty(); }
	void Reset(int32 = 0) { S.clear(); }
	void Empty(int32 = 0) { S.clear(); }
	void Reserve(int32 N) { S.reserve((size_t)N); }
	TCHAR operator[](int32 I) const { return S[(size_t)I]; }
	TCHAR& operator[](int32 I) { return S[(size_t)I]; }
	const char* begin() const { return S.data(); }
	const char* end() const { return S.data() + S.size(); }
	char* begin() { return S.data(); }
	char* end() { return S.data() + S.size(); }

	FString& operator+=(const FString& O) { S += O.S; return *this; }
	FString& operator+=(const TCHAR* O) { S += O; return *this; }
	FString& operator+=(TCHAR C) { S += C; return *this; }
	void Append(const FString& O) { S += O.S; }
	void Append(const TCHAR* O) { S += O; }
	void AppendChar(TCHAR C) { S += C; }
	void AppendInt(int32 V) { S += std::to_string(V); }

	friend FString operator+(const FString& A, const FString& B) { return FString(A.S + B.S); }
	friend FString operator+(const FString& A, const TCHAR* B) { return FString(A.S + B); }
	friend FString operator+(const TCHAR* A, const FString& B) { return FString(A + B.S); }
	friend bool operator==(const FString& A, const FString& B) { return A.S.size() == B.S.size() && SameLetters(*A, *B, B.S.size()); }
	friend bool operator==(const FString& A, const TCHAR* B) { return FCString::Stricmp(*A, B) == 0; }
	friend bool operator<(const FString& A, const FString& B) { return FCString::Stricmp(*A, *B) < 0; }
	friend bool operator>(const FString& A, const FString& B) { return FCString::Stricmp(*A, *B) > 0; }

	bool Equals(const FString& O, ESearchCase::Type Case = ESearchCase::CaseSensitive) const
	{
		return Case == ESearchCase::CaseSensitive ? S == O.S : *this == O;
	}
	int32 Compare(const FString& O, ESearchCase::Type Case = ESearchCase::CaseSensitive) const
	{
		return Case == ESearchCase::CaseSensitive ? S.compare(O.S) : FCString::Stricmp(**this, *O);
	}
	FString ToLower() const { FString R = *this; for (char& C : R.S) C = (char)ShimLower(C); return R; }
	FString ToUpper() const { FString R = *this; for (char& C : R.S) C = (C >= 'a' && C <= 'z') ? (char)(C - 32) : C; return R; }
	int32 Find(const FString& Sub, ESearchCase::Type Case = ESearchCase::IgnoreCase,
		ESearchDir::Type Dir = ESearchDir::FromStart, int32 Start = INDEX_NONE) const
	{
		if (Case == ESearchCase::CaseSensitive || Sub.S.empty())
		{
			const size_t P = Dir == ESearchDir::FromStart ? S.find(Sub.S, Start < 0 ? 0 : (size_t)Start) : S.rfind(Sub.S);
			return P == std::string::npos ? INDEX_NONE : (int32)P;
		}
		const int32 Last = Len() - Sub.Len(), First = ShimLower(Sub.S[0]);
		const auto Here = [&](int32 At) { return ShimLower(S[(size_t)At]) == First && SameLetters(S.data() + At, Sub.S.data(), Sub.S.size()); };
		if (Dir == ESearchDir::FromStart) { for (int32 At = Start < 0 ? 0 : Start; At <= Last; ++At) if (Here(At)) return At; }
		else for (int32 At = Last; At >= 0; --At) if (Here(At)) return At;
		return INDEX_NONE;
	}
	bool Contains(const FString& Sub, ESearchCase::Type Case = ESearchCase::IgnoreCase) const { return Find(Sub, Case) != INDEX_NONE; }
	bool StartsWith(const FString& P, ESearchCase::Type Case = ESearchCase::IgnoreCase) const { return P.Len() <= Len() && SameAt(0, P, Case); }
	bool EndsWith(const FString& P, ESearchCase::Type Case = ESearchCase::IgnoreCase) const { return P.Len() <= Len() && SameAt(Len() - P.Len(), P, Case); }
	bool SameAt(int32 At, const FString& P, ESearchCase::Type Case) const
	{
		return Case == ESearchCase::CaseSensitive ? S.compare((size_t)At, P.S.size(), P.S) == 0 : SameLetters(S.data() + At, P.S.data(), P.S.size());
	}
	FString Left(int32 N) const { return FString(S.substr(0, (size_t)FMath::Clamp(N, 0, Len()))); }
	FString Right(int32 N) const { return FString(S.substr((size_t)(Len() - FMath::Clamp(N, 0, Len())))); }
	FString LeftChop(int32 N) const { return Left(Len() - N); }
	FString RightChop(int32 N) const { return Right(Len() - N); }
	void LeftChopInline(int32 N) { *this = LeftChop(N); }
	void RightChopInline(int32 N) { *this = RightChop(N); }
	FString Mid(int32 Start, int32 N = INT_MAX) const { return Start >= Len() ? FString() : FString(S.substr((size_t)FMath::Max(0, Start), (size_t)N)); }
	bool FindChar(TCHAR C, int32& Out) const { const size_t P = S.find(C); Out = P == std::string::npos ? INDEX_NONE : (int32)P; return Out != INDEX_NONE; }
	bool Split(const FString& Sep, FString* L, FString* R) const
	{
		const int32 P = Find(Sep);
		if (P == INDEX_NONE) return false;
		const FString A = Left(P), B = Mid(P + Sep.Len());
		if (L) *L = A;
		if (R) *R = B;
		return true;
	}
	FString TrimEnd() const { FString R = *this; while (!R.S.empty() && std::isspace((unsigned char)R.S.back())) R.S.pop_back(); return R; }
	void TrimStartAndEndInline()
	{
		size_t A = 0, B = S.size();
		while (A < B && std::isspace((unsigned char)S[A])) ++A;
		while (B > A && std::isspace((unsigned char)S[B - 1])) --B;
		S = S.substr(A, B - A);
	}
	FString TrimStartAndEnd() const { FString R = *this; R.TrimStartAndEndInline(); return R; }
	FString Replace(const TCHAR* From, const TCHAR* To, ESearchCase::Type Case = ESearchCase::IgnoreCase) const
	{
		const FString F(From);
		FString Out, Rest = *this;
		for (int32 P; !F.IsEmpty() && (P = Rest.Find(F, Case)) != INDEX_NONE;)
		{
			Out += Rest.Left(P);
			Out += To;
			Rest = Rest.Mid(P + F.Len());
		}
		return Out + Rest;
	}
	bool IsNumeric() const { return !S.empty() && S.find_first_not_of("0123456789.-+") == std::string::npos; }
	int32 ParseIntoArray(TArray<FString>& Out, const TCHAR* Delim, bool bCullEmpty = true) const;
	int32 ParseIntoArrayWS(TArray<FString>& Out) const;
	static FString FromInt(int32 V) { return FString(std::to_string(V)); }
	static FString SanitizeFloat(double V) { char B[64]; std::snprintf(B, sizeof(B), "%.6g", V); return FString(B); }
	static FString Printf(const TCHAR* Fmt, ...) __attribute__((format(printf, 1, 2)))
	{
		va_list Args;
		va_start(Args, Fmt);
		va_list Copy;
		va_copy(Copy, Args);
		char Short[256];
		const int N = std::vsnprintf(Short, sizeof(Short), Fmt, Copy);
		va_end(Copy);
		std::string Out(Short, (size_t)(N < 0 ? 0 : FMath::Min(N, (int)sizeof(Short) - 1)));
		if (N >= (int)sizeof(Short)) { Out.resize((size_t)N); std::vsnprintf(Out.data(), (size_t)N + 1, Fmt, Args); }
		va_end(Args);
		return FString(std::move(Out));
	}
	template <class Range> static FString Join(const Range& Parts, const TCHAR* Sep)
	{
		FString Out;
		bool bFirst = true;
		for (const auto& P : Parts) { if (!bFirst) Out += Sep; bFirst = false; Out += P; }
		return Out;
	}
};

typedef FString FName;
#define NAME_None FName()
struct FText
{
	FString V;
	static FText FromString(const FString& In) { return FText{ In }; }
	const FString& ToString() const { return V; }
	bool IsEmpty() const { return V.IsEmpty(); }
};

enum class EAllowShrinking : uint8 { No, Yes };

// ---- containers -----------------------------------------------------------------------------------------

template <class T> class TArray
{
	// A plain vector, except TArray<bool>, which UE stores as real bools.
	using Store = std::conditional_t<std::is_same_v<T, bool>, uint8, T>;
	std::vector<Store> V;
	void Range(int32 I) const { if (I < 0 || I >= Num()) ShimFatal("TArray index out of range", __FILE__, __LINE__); }
	T* Ptr() { return reinterpret_cast<T*>(V.data()); }
	const T* Ptr() const { return reinterpret_cast<const T*>(V.data()); }
	template <class P> static decltype(auto) Deref(P&& X)
	{
		if constexpr (std::is_pointer_v<std::remove_reference_t<P>>) return *X; else return (X);
	}
public:
	using ElementType = T;
	TArray() = default;
	TArray(std::initializer_list<T> L) { for (const T& X : L) V.push_back(X); }

	int32 Num() const { return (int32)V.size(); }
	bool IsEmpty() const { return V.empty(); }
	bool IsValidIndex(int32 I) const { return I >= 0 && I < Num(); }
	T& operator[](int32 I) { Range(I); return Ptr()[I]; }
	const T& operator[](int32 I) const { Range(I); return Ptr()[I]; }
	T* GetData() { return Ptr(); }
	const T* GetData() const { return Ptr(); }
	T* begin() { return Ptr(); }
	T* end() { return Ptr() + V.size(); }
	const T* begin() const { return Ptr(); }
	const T* end() const { return Ptr() + V.size(); }
	T& Last(int32 FromEnd = 0) { return (*this)[Num() - 1 - FromEnd]; }
	const T& Last(int32 FromEnd = 0) const { return (*this)[Num() - 1 - FromEnd]; }

	int32 Add(const T& X) { V.push_back(X); return Num() - 1; }
	int32 Add(T&& X) { V.push_back(std::move(X)); return Num() - 1; }
	template <class... A> int32 Emplace(A&&... Args) { return Add(T(std::forward<A>(Args)...)); }
	T& AddDefaulted_GetRef() { V.emplace_back(); return Last(); }
	int32 AddDefaulted(int32 N = 1) { const int32 At = Num(); V.resize(V.size() + (size_t)N); return At; }
	int32 AddUnique(const T& X) { const int32 I = Find(X); return I != INDEX_NONE ? I : Add(X); }
	void Append(const TArray& O)
	{
		if (this == &O) { const TArray Copy = O; Append(Copy); return; }
		V.insert(V.end(), O.V.begin(), O.V.end());
	}
	void Append(std::initializer_list<T> L) { for (const T& X : L) Add(X); }
	void Insert(const T& X, int32 I) { T Copy = X; V.insert(V.begin() + I, std::move(Copy)); }
	void RemoveAt(int32 I, int32 N = 1) { if (N <= 0) return; Range(I); Range(I + N - 1); V.erase(V.begin() + I, V.begin() + I + N); }
	void RemoveAt(int32 I, int32 N, EAllowShrinking) { RemoveAt(I, N); }
	void RemoveAtSwap(int32 I) { Range(I); if (I != Num() - 1) V[(size_t)I] = std::move(V.back()); V.pop_back(); }
	int32 Remove(const T& X) { const T Copy = X; return RemoveAll([&Copy](const T& Y) { return Y == Copy; }); }
	int32 RemoveSingle(const T& X) { const int32 I = Find(X); if (I == INDEX_NONE) return 0; RemoveAt(I); return 1; }
	template <class P> int32 RemoveAll(P Pred)
	{
		const int32 Before = Num();
		V.erase(std::remove_if(V.begin(), V.end(), [&Pred](const Store& X) { return Pred(reinterpret_cast<const T&>(X)); }), V.end());
		return Before - Num();
	}
	T Pop(bool = true) { T X = std::move(Last()); V.pop_back(); return X; }
	void Push(const T& X) { Add(X); }
	void Reset(int32 = 0) { V.clear(); }
	void Empty(int32 = 0) { V.clear(); }
	void Reserve(int32 N) { V.reserve((size_t)N); }
	void SetNum(int32 N, bool = true) { V.resize((size_t)N); }
	void SetNumZeroed(int32 N) { V.resize((size_t)N); }
	void Init(const T& X, int32 N) { V.assign((size_t)N, X); }
	void Swap(int32 A, int32 B) { Range(A); Range(B); std::swap(Ptr()[A], Ptr()[B]); }

	template <class U> int32 Find(const U& X) const { for (int32 I = 0; I < Num(); ++I) if (Ptr()[I] == X) return I; return INDEX_NONE; }
	template <class U> bool Find(const U& X, int32& Out) const { Out = Find(X); return Out != INDEX_NONE; }
	template <class U> int32 FindLast(const U& X) const { for (int32 I = Num() - 1; I >= 0; --I) if (Ptr()[I] == X) return I; return INDEX_NONE; }
	template <class U> bool Contains(const U& X) const { return Find(X) != INDEX_NONE; }
	template <class U> int32 IndexOfByKey(const U& X) const { return Find(X); }
	template <class P> int32 IndexOfByPredicate(P Pred) const { for (int32 I = 0; I < Num(); ++I) if (Pred(Ptr()[I])) return I; return INDEX_NONE; }
	template <class P> bool ContainsByPredicate(P Pred) const { return IndexOfByPredicate(Pred) != INDEX_NONE; }
	template <class P> T* FindByPredicate(P Pred) { const int32 I = IndexOfByPredicate(Pred); return I == INDEX_NONE ? nullptr : Ptr() + I; }
	template <class P> const T* FindByPredicate(P Pred) const { const int32 I = IndexOfByPredicate(Pred); return I == INDEX_NONE ? nullptr : Ptr() + I; }
	template <class P> TArray FilterByPredicate(P Pred) const { TArray R; for (const T& X : *this) if (Pred(X)) R.Add(X); return R; }

	void Sort() { std::stable_sort(begin(), end()); }
	template <class P> void Sort(P Pred) { std::stable_sort(begin(), end(), [&Pred](const T& A, const T& B) { return Pred(Deref(A), Deref(B)); }); }
	template <class P> void StableSort(P Pred) { Sort(Pred); }
	friend bool operator==(const TArray& A, const TArray& B)
	{
		if (A.Num() != B.Num()) return false;
		for (int32 I = 0; I < A.Num(); ++I) if (!(A[I] == B[I])) return false;
		return true;
	}
};

namespace Algo
{
	/** Drops adjacent duplicates and returns the new length; the caller trims the array. */
	template <class T> int32 Unique(TArray<T>& A) { return (int32)(std::unique(A.begin(), A.end()) - A.begin()); }
}

inline int32 FString::ParseIntoArray(TArray<FString>& Out, const TCHAR* Delim, bool bCullEmpty) const
{
	Out.Reset();
	const size_t D = std::strlen(Delim);
	size_t At = 0;
	while (true)
	{
		const size_t P = S.find(Delim, At);
		const size_t End = P == std::string::npos ? S.size() : P;
		if (!bCullEmpty || End > At) Out.Add(FString(S.substr(At, End - At)));
		if (P == std::string::npos) break;
		At = P + D;
	}
	return Out.Num();
}

inline int32 FString::ParseIntoArrayWS(TArray<FString>& Out) const
{
	Out.Reset();
	const auto Space = [this](size_t I) { return std::isspace((unsigned char)S[I]) != 0; };
	for (size_t At = 0, End; At < S.size(); At = End)
	{
		while (At < S.size() && Space(At)) ++At;
		for (End = At; End < S.size() && !Space(End);) ++End;
		if (End > At) Out.Add(FString(S.substr(At, End - At)));
	}
	return Out.Num();
}

struct FShimHash
{
	size_t operator()(const FString& X) const
	{
		size_t H = 1469598103934665603ull;
		for (char C : X.S) { H ^= (size_t)ShimLower(C); H *= 1099511628211ull; }
		return H;
	}
	template <class T> size_t operator()(const T& X) const
	{
		if constexpr (std::is_enum_v<T>) return (size_t)X; else return std::hash<T>()(X);
	}
};

template <class T> uint32 GetTypeHash(const T& X) { return (uint32)FShimHash()(X); }
inline uint32 HashCombine(uint32 A, uint32 B) { return A ^ (B + 0x9e3779b9u + (A << 6) + (A >> 2)); }

template <class K, class V> struct TPair
{
	K Key;
	V Value;
};

/** Finds keys in the array of a TMap or TSet: a short one is searched from its start, a longer one through hashed slots,
 *  which are filled when somebody asks and thrown away when elements move. Maps are copied far more often than searched. */
class FShimIndex
{
	static constexpr int32 Short = 8;
	mutable std::vector<int32> Slots;
	template <class K> void Put(const K& Key, int32 At) const
	{
		size_t Slot = FShimHash()(Key) * 0x9E3779B97F4A7C15ull >> 20 & (Slots.size() - 1);
		while (Slots[Slot] != INDEX_NONE) Slot = (Slot + 1) & (Slots.size() - 1);
		Slots[Slot] = At;
	}
public:
	FShimIndex() = default;
	FShimIndex(const FShimIndex&) {}
	FShimIndex(FShimIndex&& O) noexcept : Slots(std::move(O.Slots)) { O.Slots.clear(); }
	FShimIndex& operator=(const FShimIndex&) { Slots.clear(); return *this; }
	FShimIndex& operator=(FShimIndex&& O) noexcept { Slots.swap(O.Slots); O.Slots.clear(); return *this; }
	void Forget() { Slots.clear(); }
	template <class K, class KeyAt> int32 Find(const K& Key, int32 Num, KeyAt At) const
	{
		if (Num <= Short)
		{
			for (int32 I = 0; I < Num; ++I) if (At(I) == Key) return I;
			return INDEX_NONE;
		}
		if (Slots.empty())
		{
			size_t Size = 32;
			while (Size < (size_t)Num * 2) Size *= 2;
			Slots.assign(Size, INDEX_NONE);
			for (int32 I = 0; I < Num; ++I) Put(At(I), I);
		}
		for (size_t Slot = FShimHash()(Key) * 0x9E3779B97F4A7C15ull >> 20 & (Slots.size() - 1); Slots[Slot] != INDEX_NONE; Slot = (Slot + 1) & (Slots.size() - 1))
		{
			if (At(Slots[Slot]) == Key) return Slots[Slot];
		}
		return INDEX_NONE;
	}
	/** The array got a new last element. */
	template <class K> void Added(const K& Key, int32 Num)
	{
		if (Slots.empty()) return;
		if (Slots.size() < (size_t)Num * 2) Slots.clear(); else Put(Key, Num - 1);
	}
};

/** Insertion-ordered hash map; element pointers are invalidated by Add, exactly like UE's. */
template <class K, class V> class TMap
{
	TArray<TPair<K, V>> E;
	FShimIndex Index;
	int32 IndexOf(const K& Key) const { return Index.Find(Key, E.Num(), [D = E.GetData()](int32 I) -> const K& { return D[I].Key; }); }
	void Reindex() { Index.Forget(); }
public:
	TMap() = default;
	TMap(std::initializer_list<TPair<K, V>> L) { for (const auto& P : L) Add(P.Key, P.Value); }
	int32 Num() const { return E.Num(); }
	bool IsEmpty() const { return E.IsEmpty(); }
	void Reset() { E.Reset(); Reindex(); }
	void Empty(int32 = 0) { Reset(); }
	void Reserve(int32) {}
	V* Find(const K& Key) { const int32 I = IndexOf(Key); return I == INDEX_NONE ? nullptr : &E.GetData()[I].Value; }
	const V* Find(const K& Key) const { const int32 I = IndexOf(Key); return I == INDEX_NONE ? nullptr : &E.GetData()[I].Value; }
	V FindRef(const K& Key) const { const V* P = Find(Key); return P ? *P : V(); }
	bool Contains(const K& Key) const { return Find(Key) != nullptr; }
	/** By reference like UE's: Add(X.Id, MoveTemp(X)) copies the key before it moves the value. */
	V& Add(const K& Key, V&& Value)
	{
		if (V* P = Find(Key)) { *P = std::move(Value); return *P; }
		E.Add(TPair<K, V>{ Key, std::move(Value) });
		Index.Added(E.Last().Key, E.Num());
		return E.Last().Value;
	}
	V& Add(const K& Key, const V& Value) { V Copy = Value; return Add(Key, std::move(Copy)); }
	V& Add(const K& Key) { return Add(Key, V()); }
	template <class U> V& Emplace(const K& Key, U&& Value) { return Add(Key, V(std::forward<U>(Value))); }
	V& FindOrAdd(const K& Key) { if (V* P = Find(Key)) return *P; return Add(Key, V()); }
	V& FindOrAdd(const K& Key, const V& D) { if (V* P = Find(Key)) return *P; return Add(Key, D); }
	V& operator[](const K& Key) { V* P = Find(Key); if (!P) ShimFatal("TMap[] missing key", __FILE__, __LINE__); return *P; }
	const V& operator[](const K& Key) const { const V* P = Find(Key); if (!P) ShimFatal("TMap[] missing key", __FILE__, __LINE__); return *P; }
	int32 Remove(const K& Key)
	{
		const int32 I = IndexOf(Key);
		if (I == INDEX_NONE) return 0;
		E.RemoveAt(I);
		Reindex();
		return 1;
	}
	bool RemoveAndCopyValue(const K& Key, V& Out) { V* P = Find(Key); if (!P) return false; Out = std::move(*P); Remove(Key); return true; }
	void Append(const TMap& O) { for (const auto& P : O) Add(P.Key, P.Value); }
	int32 GetKeys(TArray<K>& Out) const { Out.Reset(); for (const auto& P : E) Out.Add(P.Key); return Out.Num(); }
	void GenerateKeyArray(TArray<K>& Out) const { GetKeys(Out); }
	template <class P> void KeySort(P Pred) { E.Sort([&Pred](const auto& A, const auto& B) { return Pred(A.Key, B.Key); }); Reindex(); }
	auto begin() { return E.begin(); }
	auto end() { return E.end(); }
	auto begin() const { return E.begin(); }
	auto end() const { return E.end(); }

	class TIterator
	{
		TMap& M;
		int32 I = 0;
	public:
		explicit TIterator(TMap& In) : M(In) {}
		explicit operator bool() const { return I < M.E.Num(); }
		TIterator& operator++() { ++I; return *this; }
		const K& Key() const { return M.E[I].Key; }
		V& Value() const { return M.E[I].Value; }
		TPair<K, V>& operator*() const { return M.E[I]; }
		TPair<K, V>* operator->() const { return &M.E[I]; }
		void RemoveCurrent() { M.E.RemoveAt(I); M.Reindex(); --I; }
	};
	TIterator CreateIterator() { return TIterator(*this); }
	friend class TIterator;
};

template <class T> class TSet
{
	TArray<T> Items;
	FShimIndex Index;
	int32 IndexOf(const T& X) const { return Index.Find(X, Items.Num(), [D = Items.GetData()](int32 I) -> const T& { return D[I]; }); }
public:
	TSet() = default;
	TSet(std::initializer_list<T> L) { for (const T& X : L) Add(X); }
	explicit TSet(const TArray<T>& L) { for (const T& X : L) Add(X); }
	int32 Num() const { return Items.Num(); }
	bool IsEmpty() const { return Items.IsEmpty(); }
	void Add(const T& X, bool* bAlready = nullptr)
	{
		const bool B = Contains(X);
		if (bAlready) *bAlready = B;
		if (B) return;
		Items.Add(X);
		Index.Added(Items.Last(), Items.Num());
	}
	template <class A> void Append(const A& O) { for (const T& X : O) Add(X); }
	bool Contains(const T& X) const { return IndexOf(X) != INDEX_NONE; }
	int32 Remove(const T& X) { const int32 I = IndexOf(X); if (I == INDEX_NONE) return 0; Items.RemoveAt(I); Index.Forget(); return 1; }
	void Reset() { Items.Reset(); Index.Forget(); }
	void Empty(int32 = 0) { Reset(); }
	void Reserve(int32) {}
	TArray<T> Array() const { return Items; }
	const T* begin() const { return Items.begin(); }
	const T* end() const { return Items.end(); }

	class TIterator
	{
		TSet& Set;
		int32 I = 0;
	public:
		explicit TIterator(TSet& In) : Set(In) {}
		explicit operator bool() const { return I < Set.Items.Num(); }
		TIterator& operator++() { ++I; return *this; }
		const T& operator*() const { return Set.Items[I]; }
		void RemoveCurrent() { Set.Remove(Set.Items[I]); --I; }
	};
	TIterator CreateIterator() { return TIterator(*this); }
};

/** Sets a value for the length of a scope. */
template <class T> class TGuardValue
{
	T& Ref;
	T Old;
public:
	TGuardValue(T& In, const T& New) : Ref(In), Old(In) { Ref = New; }
	~TGuardValue() { Ref = Old; }
	TGuardValue(const TGuardValue&) = delete;
};

// ---- smart pointers -------------------------------------------------------------------------------------

template <class T> class TSharedPtr
{
public:
	std::shared_ptr<T> P;
	TSharedPtr() = default;
	TSharedPtr(std::nullptr_t) {}
	TSharedPtr(std::shared_ptr<T> In) : P(std::move(In)) {}
	template <class U, class = std::enable_if_t<std::is_convertible_v<U*, T*>>> TSharedPtr(const TSharedPtr<U>& O) : P(O.P) {}
	bool IsValid() const { return P != nullptr; }
	explicit operator bool() const { return IsValid(); }
	T* Get() const { return P.get(); }
	T* operator->() const { return P.get(); }
	T& operator*() const { return *P; }
	void Reset() { P.reset(); }
	TSharedPtr ToSharedRef() const { return *this; }
	TSharedPtr ToSharedPtr() const { return *this; }
	friend bool operator==(const TSharedPtr& A, const TSharedPtr& B) { return A.P == B.P; }
};
template <class T> using TSharedRef = TSharedPtr<T>;
template <class T, class... A> TSharedPtr<T> MakeShared(A&&... Args) { return TSharedPtr<T>(std::make_shared<T>(std::forward<A>(Args)...)); }
template <class T> TSharedPtr<T> MakeShareable(T* P) { return TSharedPtr<T>(std::shared_ptr<T>(P)); }

template <class T> class TUniquePtr
{
	std::unique_ptr<T> P;
public:
	TUniquePtr() = default;
	TUniquePtr(std::nullptr_t) {}
	explicit TUniquePtr(T* In) : P(In) {}
	bool IsValid() const { return P != nullptr; }
	explicit operator bool() const { return IsValid(); }
	T* Get() const { return P.get(); }
	T* operator->() const { return P.get(); }
	T& operator*() const { return *P; }
	void Reset(T* In = nullptr) { P.reset(In); }
};
template <class T, class... A> TUniquePtr<T> MakeUnique(A&&... Args) { return TUniquePtr<T>(new T(std::forward<A>(Args)...)); }

// ---- logging, files, clock, command line ----------------------------------------------------------------

/** Warnings and errors go to stderr; Display/Log are dropped unless DUEL_SHIM_VERBOSE is set. */
struct FShimLog
{
	enum EVerbosity { Fatal, Error, Warning, Display, Log, Verbose, VeryVerbose };
	static int32& WarningCount() { static int32 N = 0; return N; }
	static bool& Quiet() { static bool B = false; return B; }
	/** Asked first, so that a line nobody reads is not put together. */
	static bool Wanted(EVerbosity V)
	{
		static const bool bVerbose = std::getenv("DUEL_SHIM_VERBOSE") != nullptr;
		if (V <= Warning) ++WarningCount();
		return bVerbose || (V <= Warning && !Quiet());
	}
	/** What the line would have said is still worked out, as the engine does by default: a bad index in it must not go unseen. */
	template <class... A> static void Unread(const A&...) {}
	static void Write(EVerbosity V, const FString& Message) { std::fprintf(stderr, "%s%s\n", V <= Warning ? "[warn] " : "", *Message); }
};
#define UE_LOG(Category, Verbosity, Format, ...) (FShimLog::Wanted(FShimLog::Verbosity) ? FShimLog::Write(FShimLog::Verbosity, FString::Printf(Format, ##__VA_ARGS__)) : FShimLog::Unread(Format, ##__VA_ARGS__))
#define DECLARE_LOG_CATEGORY_EXTERN(Name, Default, All) struct FShimCategory##Name {}
#define DEFINE_LOG_CATEGORY(Name)

struct FPaths
{
	static FString& Content() { static FString P; return P; }
	static FString ProjectContentDir() { return Content(); }
	static FString ProjectSavedDir() { const char* T = std::getenv("TMPDIR"); return Join2(T ? T : "/tmp", "DuelShimSaved/"); }
	template <class... A> static FString Combine(const FString& First, const A&... Rest) { FString R = First; ((R = Join2(R, FString(Rest))), ...); return R; }
	static FString GetBaseFilename(const FString& P) { FString F = GetCleanFilename(P); const size_t D = F.S.rfind('.'); return D == std::string::npos ? F : F.Left((int32)D); }
	static FString GetCleanFilename(const FString& P) { const size_t D = P.S.rfind('/'); return D == std::string::npos ? P : P.Mid((int32)D + 1); }
	static bool DirectoryExists(const FString& P);
	static bool FileExists(const FString& P) { if (FILE* F = std::fopen(*P, "rb")) { std::fclose(F); return true; } return false; }
	static FString Join2(const FString& A, const FString& B) { return A.IsEmpty() ? B : (A.EndsWith("/") ? A + B : A + "/" + B); }
};
inline FString operator/(const FString& A, const FString& B) { return FPaths::Join2(A, B); }

struct FFileHelper
{
	static bool LoadFileToString(FString& Out, const TCHAR* Path)
	{
		FILE* F = std::fopen(Path, "rb");
		if (!F) return false;
		std::string Data;
		char Buf[65536];
		for (size_t N; (N = std::fread(Buf, 1, sizeof(Buf), F)) > 0;) Data.append(Buf, N);
		std::fclose(F);
		if (Data.size() >= 3 && Data.compare(0, 3, "\xEF\xBB\xBF") == 0) Data.erase(0, 3);
		Out = FString(std::move(Data));
		return true;
	}
	static bool SaveStringToFile(const FString& In, const TCHAR* Path)
	{
		FILE* F = std::fopen(Path, "wb");
		if (!F) return false;
		std::fwrite(In.S.data(), 1, In.S.size(), F);
		std::fclose(F);
		return true;
	}
};

struct FDateTime
{
	int64 Ticks = 0;
	int64 GetTicks() const { return Ticks; }
};
struct FFileStatData
{
	FDateTime ModificationTime;
	int64 FileSize = -1;
	bool bIsDirectory = false;
};

class IFileManager
{
public:
	static IFileManager& Get() { static IFileManager M; return M; }
	void FindFiles(TArray<FString>& Out, const TCHAR* Pattern, bool bFiles, bool bDirs) const;
	/** Directory + extension overload. */
	void FindFiles(TArray<FString>& Out, const TCHAR* Directory, const TCHAR* Extension) const;
	bool MakeDirectory(const TCHAR* Path, bool bTree = false) const;
	bool DeleteDirectory(const TCHAR* Path, bool bRequireExists = false, bool bTree = false) const;
	bool DirectoryExists(const TCHAR* Path) const;
	bool IterateDirectoryStat(const TCHAR* Directory, TFunctionRef<bool(const TCHAR*, const FFileStatData&)> Visit) const;
	bool FileExists(const TCHAR* Path) const { return FPaths::FileExists(Path); }
};

enum class EGuidFormats { Digits };
struct FGuid
{
	uint32 Part[4] = {};
	static FGuid NewGuid() { static uint32 Next = 0; FGuid G; G.Part[0] = (uint32)std::time(nullptr); G.Part[3] = ++Next; return G; }
	FString ToString(EGuidFormats) const { return FString::Printf("%08X%08X%08X%08X", Part[0], Part[1], Part[2], Part[3]); }
};

struct FPlatformTime
{
	static uint64 Cycles64() { return (uint64)std::chrono::steady_clock::now().time_since_epoch().count(); }
	/** Duels are dealt by the clock; a check that has to repeat one sets this, and the clock counts from there. */
	static uint32& Fixed() { static uint32 C = 0; return C; }
	static uint32 Cycles() { return Fixed() != 0 ? Fixed() += 1000003u : (uint32)Cycles64(); }
	static double Seconds() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
};
struct FPlatformMisc { static void RequestExit(bool) {} static void RequestExitWithStatus(bool, uint8, const TCHAR* = nullptr) {} };
struct FCommandLine { static FString& Line() { static FString L; return L; } static const TCHAR* Get() { return *Line(); } };
struct FParse
{
	static bool Param(const TCHAR* Line, const TCHAR* Name) { return FString(Line).Contains(FString("-") + Name); }
	static bool Value(const TCHAR* Line, const TCHAR* Match, FString& Out)
	{
		const FString L(Line);
		const int32 P = L.Find(Match);
		if (P == INDEX_NONE) return false;
		const FString Rest = L.Mid(P + FCString::Strlen(Match));
		int32 E;
		Out = Rest.FindChar(' ', E) ? Rest.Left(E) : Rest;
		return true;
	}
	static bool Value(const TCHAR* Line, const TCHAR* Match, int32& Out) { FString S; if (!Value(Line, Match, S)) return false; Out = FCString::Atoi(*S); return true; }
};

// ---- math types and multicast delegates -------------------------------------------------------------------

struct FVector
{
	double X = 0, Y = 0, Z = 0;
	FVector() = default;
	FVector(double InX, double InY, double InZ) : X(InX), Y(InY), Z(InZ) {}
	static const FVector ZeroVector;
};
inline const FVector FVector::ZeroVector{};
struct FVector2D
{
	double X = 0, Y = 0;
	FVector2D() = default;
	FVector2D(double InX, double InY) : X(InX), Y(InY) {}
	FVector2D operator+(const FVector2D& O) const { return { X + O.X, Y + O.Y }; }
	FVector2D operator-(const FVector2D& O) const { return { X - O.X, Y - O.Y }; }
	FVector2D operator*(double K) const { return { X * K, Y * K }; }
	double Size() const { return std::sqrt(X * X + Y * Y); }
	static const FVector2D ZeroVector;
};
inline const FVector2D FVector2D::ZeroVector{};
struct FColor
{
	uint8 R = 0, G = 0, B = 0, A = 255;
	FColor() = default;
	FColor(uint8 InR, uint8 InG, uint8 InB, uint8 InA = 255) : R(InR), G(InG), B(InB), A(InA) {}
	static FColor FromHex(const FString& Hex)
	{
		const unsigned long V = std::strtoul(*Hex, nullptr, 16);
		return FColor((uint8)(V >> 16), (uint8)(V >> 8), (uint8)V);
	}
};
struct FLinearColor
{
	float R = 0, G = 0, B = 0, A = 1;
	FLinearColor() = default;
	FLinearColor(float InR, float InG, float InB, float InA = 1.f) : R(InR), G(InG), B(InB), A(InA) {}
	static float FromSRGB(uint8 V) { const float F = V / 255.f; return F <= 0.04045f ? F / 12.92f : std::pow((F + 0.055f) / 1.055f, 2.4f); }
	static FLinearColor FromSRGBColor(const FColor& C) { return { FromSRGB(C.R), FromSRGB(C.G), FromSRGB(C.B), C.A / 255.f }; }
	FLinearColor operator*(float K) const { return { R * K, G * K, B * K, A * K }; }
	FLinearColor operator*(const FLinearColor& O) const { return { R * O.R, G * O.G, B * O.B, A * O.A }; }
	FLinearColor operator+(const FLinearColor& O) const { return { R + O.R, G + O.G, B + O.B, A + O.A }; }
	static const FLinearColor White, Black, Transparent;
};
inline const FLinearColor FLinearColor::White(1, 1, 1, 1), FLinearColor::Black(0, 0, 0, 1), FLinearColor::Transparent(0, 0, 0, 0);

/** AddDynamic is a macro in UE; as a member template the call sites read the same. */
template <class... P> struct TShimMulticast
{
	struct FBinding { void* Object; std::function<void(P...)> Call; };
	std::vector<FBinding> Bound;
	template <class U, class C, class... Q> void AddDynamic(U* Object, void (C::*Fn)(Q...))
	{
		Bound.push_back({ Object, [Object, Fn](P... Args) { (Object->*Fn)(Args...); } });
	}
	template <class U, class C, class... Q> void AddUniqueDynamic(U* Object, void (C::*Fn)(Q...)) { RemoveAll(Object); AddDynamic(Object, Fn); }
	template <class U, class C, class... Q> void RemoveDynamic(U* Object, void (C::*)(Q...)) { RemoveAll(Object); }
	void RemoveAll(const void* Object)
	{
		Bound.erase(std::remove_if(Bound.begin(), Bound.end(), [Object](const FBinding& B) { return B.Object == Object; }), Bound.end());
	}
	bool IsBound() const { return !Bound.empty(); }
	void Broadcast(P... Args) const { const auto Copy = Bound; for (const FBinding& B : Copy) B.Call(Args...); }
};
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE(Name) struct Name : TShimMulticast<> {}
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(Name, T1, N1) struct Name : TShimMulticast<T1> {}
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(Name, T1, N1, T2, N2) struct Name : TShimMulticast<T1, T2> {}
#define DECLARE_DYNAMIC_MULTICAST_DELEGATE_ThreeParams(Name, T1, N1, T2, N2, T3, N3) struct Name : TShimMulticast<T1, T2, T3> {}

// ---- engine objects the duel code mentions but never needs headless ----------------------------------------

struct FTickerDelegate
{
	template <class... A> static FTickerDelegate CreateUObject(A&&...) { return {}; }
	template <class... A> static FTickerDelegate CreateLambda(A&&...) { return {}; }
};
struct FTSTicker
{
	struct FDelegateHandle { bool IsValid() const { return false; } void Reset() {} };
	static FTSTicker& GetCoreTicker() { static FTSTicker T; return T; }
	FDelegateHandle AddTicker(const FTickerDelegate&, float = 0.f) { return {}; }
	void RemoveTicker(const FDelegateHandle&) {}
};
class UObject;
class UWorld;
struct UClass { bool ImplementsInterface(const UClass*) const { return true; } };
class UObject
{
public:
	virtual ~UObject() = default;
	static UClass* StaticClass() { static UClass C; return &C; }
	UClass* GetClass() const { return StaticClass(); }
	FString GetName() const { return "Object"; }
	UWorld* GetWorld() const { return nullptr; }
};
template <class To, class From> To* Cast(From* P) { return dynamic_cast<To*>(P); }
template <class T> class TWeakObjectPtr
{
	T* P = nullptr;
public:
	TWeakObjectPtr() = default;
	TWeakObjectPtr(T* In) : P(In) {}
	bool IsValid() const { return P != nullptr; }
	T* Get() const { return P; }
	T* operator->() const { return P; }
	void Reset() { P = nullptr; }
};
template <class T> struct TObjectPtr
{
	T* P = nullptr;
	TObjectPtr(T* In = nullptr) : P(In) {}
	T* Get() const { return P; }
	T* operator->() const { return P; }
	operator T*() const { return P; }
};
inline UObject* GetTransientPackage() { return nullptr; }
/** Garbage collected by never being freed before exit. */
template <class T> T* NewObject(UObject* = nullptr) { static std::vector<std::unique_ptr<T>> Alive; Alive.push_back(std::make_unique<T>()); return Alive.back().get(); }
class UInterface : public UObject {};
class USaveGame : public UObject {};
class FSubsystemCollectionBase { public: template <class T> T* InitializeDependency() { return nullptr; } };
/** One process-wide game instance; the runner registers the subsystems it creates. */
class UGameInstance : public UObject
{
	template <class T> static T*& Slot() { static T* P = nullptr; return P; }
public:
	static UGameInstance* Get() { static UGameInstance G; return &G; }
	template <class T> static void Register(T* P) { Slot<T>() = P; }
	template <class T> T* GetSubsystem() const { return Slot<T>(); }
	UWorld* GetWorld() const { return nullptr; }
};
class UWorld : public UObject
{
public:
	/** Seconds of game time; only the UI host moves it. */
	double Seconds = 0;
	float GetTimeSeconds() const { return (float)Seconds; }
	bool HasBegunPlay() const { return false; }
	UGameInstance* GetGameInstance() const { return UGameInstance::Get(); }
};
class UGameInstanceSubsystem : public UObject
{
public:
	typedef UGameInstanceSubsystem Super;
	virtual void Initialize(FSubsystemCollectionBase&) {}
	virtual void Deinitialize() {}
	UGameInstance* GetGameInstance() const { return UGameInstance::Get(); }
};
struct FConsoleCommandWithWorldAndArgsDelegate { template <class F> static FConsoleCommandWithWorldAndArgsDelegate CreateLambda(F&&) { return {}; } };
struct FConsoleCommandWithWorldDelegate { template <class F> static FConsoleCommandWithWorldDelegate CreateLambda(F&&) { return {}; } };
struct FAutoConsoleCommandWithWorldAndArgs { FAutoConsoleCommandWithWorldAndArgs(const TCHAR*, const TCHAR*, const FConsoleCommandWithWorldAndArgsDelegate&) {} };
struct FAutoConsoleCommandWithWorld { FAutoConsoleCommandWithWorld(const TCHAR*, const TCHAR*, const FConsoleCommandWithWorldDelegate&) {} };

// ---- JSON -----------------------------------------------------------------------------------------------

enum class EJson { None, Null, String, Number, Boolean, Array, Object };
class FJsonObject;

class FJsonValue
{
public:
	EJson Type = EJson::Null;
	double N = 0;
	bool B = false;
	FString S;
	TArray<TSharedPtr<FJsonValue>> A;
	TSharedPtr<FJsonObject> O;

	bool IsNull() const { return Type == EJson::Null || Type == EJson::None; }
	bool TryGetNumber(double& Out) const
	{
		if (Type == EJson::Number) { Out = N; return true; }
		if (Type == EJson::String && S.IsNumeric()) { Out = std::atof(*S); return true; }
		if (Type == EJson::Boolean) { Out = B ? 1.0 : 0.0; return true; }
		return false;
	}
	bool TryGetNumber(int32& Out) const { double D; if (!TryGetNumber(D) || D < INT_MIN || D > INT_MAX) return false; Out = FMath::RoundToInt(D); return true; }
	bool TryGetNumber(float& Out) const { double D; if (!TryGetNumber(D)) return false; Out = (float)D; return true; }
	bool TryGetString(FString& Out) const
	{
		if (Type == EJson::String) { Out = S; return true; }
		if (Type == EJson::Number) { Out = FString::SanitizeFloat(N); return true; }
		if (Type == EJson::Boolean) { Out = B ? "true" : "false"; return true; }
		return false;
	}
	bool TryGetBool(bool& Out) const
	{
		if (Type == EJson::Boolean) { Out = B; return true; }
		if (Type == EJson::Number) { Out = N != 0; return true; }
		if (Type == EJson::String) { Out = S.ToLower() == FString("true") || S == FString("1"); return true; }
		return false;
	}
	bool TryGetArray(const TArray<TSharedPtr<FJsonValue>>*& Out) const { if (Type != EJson::Array) return false; Out = &A; return true; }
	bool TryGetObject(const TSharedPtr<FJsonObject>*& Out) const { if (Type != EJson::Object) return false; Out = &O; return true; }
	double AsNumber() const { double D = 0; TryGetNumber(D); return D; }
	FString AsString() const { FString R; TryGetString(R); return R; }
	bool AsBool() const { bool R = false; TryGetBool(R); return R; }
	const TArray<TSharedPtr<FJsonValue>>& AsArray() const { return A; }
	const TSharedPtr<FJsonObject>& AsObject() const { return O; }
};
class FJsonValueString : public FJsonValue { public: explicit FJsonValueString(const FString& V) { Type = EJson::String; S = V; } };
class FJsonValueNumber : public FJsonValue { public: explicit FJsonValueNumber(double V) { Type = EJson::Number; N = V; } };
class FJsonValueBoolean : public FJsonValue { public: explicit FJsonValueBoolean(bool V) { Type = EJson::Boolean; B = V; } };
class FJsonValueArray : public FJsonValue { public: explicit FJsonValueArray(const TArray<TSharedPtr<FJsonValue>>& V) { Type = EJson::Array; A = V; } };
class FJsonValueObject : public FJsonValue { public: explicit FJsonValueObject(const TSharedPtr<FJsonObject>& V) { Type = EJson::Object; O = V; } };

/** The name of a field as the callers have it, literal or string: looked up without making a string of it. */
struct FShimFieldName
{
	const TCHAR* Text;
	size_t Length;
	FShimFieldName(const TCHAR* In) : Text(In), Length(std::strlen(In)) {}
	FShimFieldName(const FString& In) : Text(*In), Length(In.S.size()) {}
};

class FJsonObject
{
public:
	using FStringType = FString;
	TMap<FString, TSharedPtr<FJsonValue>> Values;

	/** Objects have a handful of fields. */
	const FJsonValue* Field(FShimFieldName F) const
	{
		for (const auto& P : Values) if (P.Key.S.size() == F.Length && FString::SameLetters(*P.Key, F.Text, F.Length)) return P.Value.Get();
		return nullptr;
	}
	bool HasField(FShimFieldName F) const
	{
		for (const auto& P : Values) if (P.Key.S.size() == F.Length && FString::SameLetters(*P.Key, F.Text, F.Length)) return true;
		return false;
	}
	template <EJson T> bool HasTypedField(FShimFieldName F) const { const FJsonValue* V = Field(F); return V && V->Type == T; }
	TSharedPtr<FJsonValue> TryGetField(const FString& F) const { const auto* V = Values.Find(F); return V ? *V : TSharedPtr<FJsonValue>(); }
	template <class Num> bool TryGetNumberField(FShimFieldName F, Num& Out) const { const FJsonValue* V = Field(F); return V && V->TryGetNumber(Out); }
	bool TryGetStringField(FShimFieldName F, FString& Out) const { const FJsonValue* V = Field(F); return V && V->TryGetString(Out); }
	bool TryGetBoolField(FShimFieldName F, bool& Out) const { const FJsonValue* V = Field(F); return V && V->TryGetBool(Out); }
	bool TryGetArrayField(FShimFieldName F, const TArray<TSharedPtr<FJsonValue>>*& Out) const { const FJsonValue* V = Field(F); return V && V->TryGetArray(Out); }
	bool TryGetObjectField(FShimFieldName F, const TSharedPtr<FJsonObject>*& Out) const { const FJsonValue* V = Field(F); return V && V->TryGetObject(Out); }
	double GetNumberField(FShimFieldName F) const { double D = 0; TryGetNumberField(F, D); return D; }
	int32 GetIntegerField(FShimFieldName F) const { return FMath::RoundToInt(GetNumberField(F)); }
	FString GetStringField(FShimFieldName F) const { FString R; TryGetStringField(F, R); return R; }
	bool GetBoolField(FShimFieldName F) const { bool R = false; TryGetBoolField(F, R); return R; }
	void SetField(const FString& F, const TSharedPtr<FJsonValue>& V) { Values.Add(F, V); }
	void SetNumberField(const FString& F, double V) { Values.Add(F, MakeShared<FJsonValueNumber>(V)); }
	void SetStringField(const FString& F, const FString& V) { Values.Add(F, MakeShared<FJsonValueString>(V)); }
	void SetBoolField(const FString& F, bool V) { Values.Add(F, MakeShared<FJsonValueBoolean>(V)); }
	void SetArrayField(const FString& F, const TArray<TSharedPtr<FJsonValue>>& V) { Values.Add(F, MakeShared<FJsonValueArray>(V)); }
	void SetObjectField(const FString& F, const TSharedPtr<FJsonObject>& V) { Values.Add(F, MakeShared<FJsonValueObject>(V)); }
	void RemoveField(const FString& F) { Values.Remove(F); }
};

template <class C = TCHAR> struct TJsonReader { FString Text; FString Error; const FString& GetErrorMessage() const { return Error; } };
template <class C = TCHAR> struct TJsonReaderFactory
{
	static TSharedRef<TJsonReader<C>> Create(const FString& In) { auto R = MakeShared<TJsonReader<C>>(); R->Text = In; return R; }
};

/** Writes compact JSON; the game only ever reads it back. */
template <class C = TCHAR> struct TJsonWriter { FString* Out = nullptr; };
template <class C = TCHAR> struct TJsonWriterFactory
{
	static TSharedRef<TJsonWriter<C>> Create(FString* Out) { auto W = MakeShared<TJsonWriter<C>>(); W->Out = Out; return W; }
};

struct FJsonSerializer
{
	template <class C> static bool Serialize(const TSharedPtr<FJsonObject>& Object, const TSharedPtr<TJsonWriter<C>>& Writer)
	{
		if (!Object.IsValid()) return false;
		Write(FJsonValueObject(Object), Writer->Out->S);
		return true;
	}
	template <class C> static bool Deserialize(const TSharedPtr<TJsonReader<C>>& R, TSharedPtr<FJsonValue>& Out)
	{
		const char* P = *R->Text;
		const char* End = P + R->Text.Len();
		Out = Parse(P, End, R->Error);
		Space(P, End);
		if (Out.IsValid() && P != End) { R->Error = "trailing characters"; Out.Reset(); }
		return Out.IsValid();
	}
	template <class C> static bool Deserialize(const TSharedPtr<TJsonReader<C>>& R, TSharedPtr<FJsonObject>& Out)
	{
		TSharedPtr<FJsonValue> V;
		if (!Deserialize(R, V) || V->Type != EJson::Object) return false;
		Out = V->O;
		return true;
	}
	template <class C> static bool Deserialize(const TSharedPtr<TJsonReader<C>>& R, TArray<TSharedPtr<FJsonValue>>& Out)
	{
		TSharedPtr<FJsonValue> V;
		if (!Deserialize(R, V) || V->Type != EJson::Array) return false;
		Out = V->A;
		return true;
	}
private:
	static void Space(const char*& P, const char* E) { while (P < E && std::isspace((unsigned char)*P)) ++P; }
	static bool Str(const char*& P, const char* E, std::string& Out);
	static void Write(const FJsonValue& V, std::string& Out);
	static void WriteString(const std::string& In, std::string& Out);
	static TSharedPtr<FJsonValue> Parse(const char*& P, const char* E, FString& Error);
};

// ---- automation tests -------------------------------------------------------------------------------------

#define WITH_DEV_AUTOMATION_TESTS 1
namespace EAutomationTestFlags { enum { EditorContext = 1, EngineFilter = 2 }; }
class FAutomationTestBase
{
public:
	FString Name;
	int32 Checks = 0, Failures = 0;
	explicit FAutomationTestBase(const TCHAR* InName) : Name(InName) { All().push_back(this); }
	virtual ~FAutomationTestBase() = default;
	virtual bool RunTest(const FString& Parameters) = 0;
	static std::vector<FAutomationTestBase*>& All() { static std::vector<FAutomationTestBase*> Tests; return Tests; }
	void AddError(const FString& What) { ++Failures; std::printf("FAIL %s: %s\n", *Name, *What); }
	bool TestTrue(const FString& What, bool b) { ++Checks; if (!b) AddError(What); return b; }
	bool TestFalse(const FString& What, bool b) { return TestTrue(What, !b); }
	template <class T> bool TestNotNull(const FString& What, const T* P) { return TestTrue(What, P != nullptr); }
	template <class A, class B> bool TestEqual(const FString& What, const A& Got, const B& Want) { return TestTrue(What, Got == Want); }
};
#define IMPLEMENT_SIMPLE_AUTOMATION_TEST(Class, Title, Flags) \
	struct Class : FAutomationTestBase { using FAutomationTestBase::FAutomationTestBase; bool RunTest(const FString& Parameters) override; }; \
	static Class Class##Instance(Title);
