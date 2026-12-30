// Rays, distances and pictures for the world tests: the island's triangles in a two-level bounding volume hierarchy, the way
// a GPU ray tracer (and Unreal's physics scene) holds them - one tree per mesh, one over its placed instances.
//
// kernel.py builds this into a shared library and calls the functions at the end of the file through ctypes. All lengths
// are Unreal centimetres, x east, y south, z up. A mesh's tree lives in a block of memory laid out below (Header), which
// kernel.py keeps in a file and maps, so that a test pays only for the meshes it touches.
//
// Standard C++20 and SSE2 only: clang, gcc and MSVC build it.

#include <algorithm>
#include <atomic>
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <emmintrin.h>
#include <functional>
#include <thread>
#include <vector>

#if defined(_MSC_VER)
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace
{
struct V3 { float X, Y, Z; };
struct D3 { double X, Y, Z; };
inline V3 operator+(V3 A, V3 B) { return { A.X + B.X, A.Y + B.Y, A.Z + B.Z }; }
inline V3 operator-(V3 A, V3 B) { return { A.X - B.X, A.Y - B.Y, A.Z - B.Z }; }
inline V3 operator*(V3 A, float S) { return { A.X * S, A.Y * S, A.Z * S }; }
inline float Dot(V3 A, V3 B) { return A.X * B.X + A.Y * B.Y + A.Z * B.Z; }
inline V3 Cross(V3 A, V3 B) { return { A.Y * B.Z - A.Z * B.Y, A.Z * B.X - A.X * B.Z, A.X * B.Y - A.Y * B.X }; }
inline float Length(V3 A) { return std::sqrt(Dot(A, A)); }
inline V3 Unit(V3 A) { const float L = Length(A); return L > 0.f ? A * (1.f / L) : V3{ 0.f, 0.f, 0.f }; }
inline float At(const V3& A, int I) { return (&A.X)[I]; }

/** A box with its children: Count == 0: two inner children at First and First + 1; else Count triangles from First. */
struct Node
{
	V3 Lo; int32_t First;
	V3 Hi; int32_t Count;
};
static_assert(sizeof(Node) == 32);

struct Header
{
	uint32_t Magic, Version;
	int32_t Tris, Nodes, Slots, Pad;
	int64_t OffCorners, OffNodes, OffIds, OffSlots, OffNormals, OffUvs, OffColours, Size;
};
constexpr uint32_t Magic = 0x44574b31;     // "DWK1"
constexpr int LeafSize = 4;

/** A mesh block seen through its pointers. Corners are stored per triangle, in the order of the leaves. */
struct Mesh
{
	const Header* H = nullptr;
	const V3* Corner = nullptr;            // 3 per triangle
	const Node* Nodes = nullptr;
	const int32_t* Id = nullptr;           // the triangle's number in the file
	const uint16_t* Slot = nullptr;
	const int8_t* Normal = nullptr;        // 9 per triangle, or null
	const float* Uv = nullptr;             // 6 per triangle, or null
	const uint8_t* Colour = nullptr;       // 12 per triangle, or null
};

Mesh View(const uint8_t* Block)
{
	Mesh M;
	M.H = reinterpret_cast<const Header*>(Block);
	M.Corner = reinterpret_cast<const V3*>(Block + M.H->OffCorners);
	M.Nodes = reinterpret_cast<const Node*>(Block + M.H->OffNodes);
	M.Id = reinterpret_cast<const int32_t*>(Block + M.H->OffIds);
	M.Slot = reinterpret_cast<const uint16_t*>(Block + M.H->OffSlots);
	if (M.H->OffNormals) M.Normal = reinterpret_cast<const int8_t*>(Block + M.H->OffNormals);
	if (M.H->OffUvs) M.Uv = reinterpret_cast<const float*>(Block + M.H->OffUvs);
	if (M.H->OffColours) M.Colour = Block + M.H->OffColours;
	return M;
}

// ---- building ---------------------------------------------------------------------------------------------------------

struct Box
{
	V3 Lo{ FLT_MAX, FLT_MAX, FLT_MAX }, Hi{ -FLT_MAX, -FLT_MAX, -FLT_MAX };
	void Add(V3 P)
	{
		Lo = { std::min(Lo.X, P.X), std::min(Lo.Y, P.Y), std::min(Lo.Z, P.Z) };
		Hi = { std::max(Hi.X, P.X), std::max(Hi.Y, P.Y), std::max(Hi.Z, P.Z) };
	}
	void Add(const Box& B) { Add(B.Lo); Add(B.Hi); }
	float Area() const
	{
		const V3 D = Hi - Lo;
		return D.X < 0.f ? 0.f : D.X * D.Y + D.Y * D.Z + D.Z * D.X;
	}
};

/** Splits Order[First, First + Count) by the binned surface area heuristic until the leaves are small. */
void BuildTree(const std::vector<Box>& Bounds, std::vector<int32_t>& Order, std::vector<Node>& Nodes, int Leaf)
{
	std::vector<V3> Centre(Bounds.size());
	for (size_t I = 0; I < Bounds.size(); ++I) Centre[I] = (Bounds[I].Lo + Bounds[I].Hi) * 0.5f;
	Nodes.clear();
	Nodes.push_back({ {}, 0, {}, (int32_t)Order.size() });
	std::vector<int32_t> Open{ 0 };
	while (!Open.empty())
	{
		const int32_t At0 = Open.back();
		Open.pop_back();
		const int32_t First = Nodes[At0].First, Count = Nodes[At0].Count;
		Box Whole, Middles;
		for (int32_t I = First; I < First + Count; ++I) { Whole.Add(Bounds[Order[I]]); Middles.Add(Centre[Order[I]]); }
		Nodes[At0].Lo = Whole.Lo;
		Nodes[At0].Hi = Whole.Hi;
		if (Count <= Leaf) continue;

		constexpr int Bins = 16;
		float Best = FLT_MAX;
		int BestAxis = -1, BestBin = 0;
		for (int Axis = 0; Axis < 3; ++Axis)
		{
			const float Low = ::At(Middles.Lo, Axis), Span = ::At(Middles.Hi, Axis) - Low;
			if (!(Span > 0.f)) continue;
			Box B[Bins];
			int N[Bins] = {};
			for (int32_t I = First; I < First + Count; ++I)
			{
				const int K = std::min(Bins - 1, (int)((::At(Centre[Order[I]], Axis) - Low) / Span * Bins));
				B[K].Add(Bounds[Order[I]]);
				++N[K];
			}
			float Right[Bins];
			Box Sum;
			int NumRight = 0;
			for (int K = Bins - 1; K > 0; --K)
			{
				if (N[K]) Sum.Add(B[K]);
				NumRight += N[K];
				Right[K] = NumRight ? Sum.Area() * (float)NumRight : FLT_MAX;
			}
			Sum = Box();
			int NumLeft = 0;
			for (int K = 0; K < Bins - 1; ++K)
			{
				if (N[K]) Sum.Add(B[K]);
				NumLeft += N[K];
				if (!NumLeft || Right[K + 1] == FLT_MAX) continue;
				const float Cost = Sum.Area() * (float)NumLeft + Right[K + 1];
				if (Cost < Best) { Best = Cost; BestAxis = Axis; BestBin = K; }
			}
		}
		int32_t Mid;
		if (BestAxis < 0) Mid = First + Count / 2;       // all in one place
		else
		{
			const float Low = ::At(Middles.Lo, BestAxis), Span = ::At(Middles.Hi, BestAxis) - Low;
			const auto It = std::partition(Order.begin() + First, Order.begin() + First + Count, [&](int32_t O)
				{ return std::min(Bins - 1, (int)((::At(Centre[O], BestAxis) - Low) / Span * Bins)) <= BestBin; });
			Mid = (int32_t)(It - Order.begin());
		}
		const int32_t Kid = (int32_t)Nodes.size();
		Nodes[At0].First = Kid;
		Nodes[At0].Count = 0;
		Nodes.push_back({ {}, First, {}, Mid - First });
		Nodes.push_back({ {}, Mid, {}, First + Count - Mid });
		Open.push_back(Kid);
		Open.push_back(Kid + 1);
	}
}

// ---- the scene --------------------------------------------------------------------------------------------------------

struct Instance
{
	int32_t Mesh;
	uint32_t Mask;
	double Pos[3];
	float To[9];                           // local axes in the world, scaled (rows: x, y, z axis)
	float From[9];                         // world to local
	float Scale;                           // the smallest axis
	bool bEven;                            // all axes alike: distances in the mesh times Scale are distances in the world
	int32_t MatBase;                       // material of slot S: Scene::SlotMat[MatBase + S]
};

struct Scene
{
	std::vector<Mesh> Meshes;
	std::vector<Instance> Items;
	std::vector<int32_t> SlotMat;
	std::vector<uint32_t> MatFlags;
	std::vector<Node> Nodes;
	std::vector<int32_t> Order;
};
enum : uint32_t { MatTwoSided = 1, MatTranslucent = 2, MatFrontOnly = 4 };     // FrontOnly: an ink hull, meant to vanish from behind

inline V3 Rotate(const float* M, V3 P) { return { P.X * M[0] + P.Y * M[3] + P.Z * M[6], P.X * M[1] + P.Y * M[4] + P.Z * M[7], P.X * M[2] + P.Y * M[5] + P.Z * M[8] }; }

struct Hit
{
	double T = DBL_MAX;                    // in lengths of the ray's direction
	int32_t Item = -1, Tri = -1;           // Tri: position in the mesh block
	float U = 0.f, V = 0.f;
	bool Back = false;                     // the ray came from behind the surface
};

struct LocalRay
{
	V3 O, D, Inv;
	__m128 VO, VI;
	LocalRay(V3 InO, V3 InD) : O(InO), D(InD)
	{
		const auto Safe = [](float X) { return 1.f / (std::fabs(X) > 1e-20f ? X : std::copysign(1e-20f, X)); };
		Inv = { Safe(D.X), Safe(D.Y), Safe(D.Z) };
		VO = _mm_set_ps(0.f, O.Z, O.Y, O.X);
		VI = _mm_set_ps(0.f, Inv.Z, Inv.Y, Inv.X);
	}
	/** Where the ray enters the box, or FLT_MAX. */
	float Enter(const Node& N, float Far) const
	{
		const __m128 A = _mm_mul_ps(_mm_sub_ps(_mm_loadu_ps(&N.Lo.X), VO), VI);
		const __m128 B = _mm_mul_ps(_mm_sub_ps(_mm_loadu_ps(&N.Hi.X), VO), VI);
		const __m128 Mn = _mm_min_ps(A, B), Mx = _mm_max_ps(A, B);
		alignas(16) float L[4], H[4];
		_mm_store_ps(L, Mn);
		_mm_store_ps(H, Mx);
		const float In = std::max(std::max(L[0], L[1]), std::max(L[2], 0.f));
		const float Out = std::min(std::min(H[0], H[1]), std::min(H[2], Far)) * 1.0000005f;
		return In <= Out ? In : FLT_MAX;
	}
};

/** Visits the leaves a ray passes, near ones first; Leaf(first, count, far) returns the new far end. */
template <class F> void Walk(const Node* Nodes, const LocalRay& R, float& Far, F&& Leaf)
{
	struct Todo { int32_t N; float In; };
	Todo Stack[96];
	int Top = 0;
	float In = R.Enter(Nodes[0], Far);
	if (In == FLT_MAX) return;
	int32_t At0 = 0;
	for (;;)
	{
		const Node& N = Nodes[At0];
		if (N.Count > 0 || N.First == 0) Leaf(N.First, N.Count);
		else
		{
			const float A = R.Enter(Nodes[N.First], Far), B = R.Enter(Nodes[N.First + 1], Far);
			const int32_t Near = A <= B ? N.First : N.First + 1, Other = A <= B ? N.First + 1 : N.First;
			if (std::max(A, B) != FLT_MAX && Top < 96) Stack[Top++] = { Other, std::max(A, B) };
			if (std::min(A, B) != FLT_MAX) { At0 = Near; continue; }
		}
		do
		{
			if (Top == 0) return;
			--Top;
		} while (Stack[Top].In > Far);
		At0 = Stack[Top].N;
	}
}

enum ELeave { LeaveNone, LeaveInkBacks, LeaveBacks, LeaveFronts };          // ink hulls from behind; all one-sided surfaces from behind; from the front

/** Nearest triangle of the scene along O + t D, From < t < H.T. Any: the first found is enough. Leave: surfaces
 *  that are not there for this ray. Skip: an item that is not there. */
void Trace(const Scene& S, D3 O, D3 D, double From, uint32_t Mask, bool bOpaqueOnly, bool bAny, Hit& H, ELeave Leave = LeaveNone, int32_t Skip = -1)
{
	if (S.Nodes.empty()) return;
	const LocalRay World({ (float)O.X, (float)O.Y, (float)O.Z }, { (float)D.X, (float)D.Y, (float)D.Z });
	float Far = H.T >= FLT_MAX ? FLT_MAX : (float)H.T;
	Walk(S.Nodes.data(), World, Far, [&](int32_t First, int32_t Count)
	{
		for (int32_t K = First; K < First + Count && Far >= 0.f; ++K)
		{
			const int32_t Item = S.Order[K];
			const Instance& I = S.Items[Item];
			if (!(I.Mask & Mask) || Item == Skip) continue;
			const Mesh& M = S.Meshes[I.Mesh];
			const LocalRay R(Rotate(I.From, { (float)(O.X - I.Pos[0]), (float)(O.Y - I.Pos[1]), (float)(O.Z - I.Pos[2]) }),
				Rotate(I.From, World.D));
			Walk(M.Nodes, R, Far, [&](int32_t FirstTri, int32_t NumTris)
			{
				for (int32_t T = FirstTri; T < FirstTri + NumTris; ++T)
				{
					const V3 A = M.Corner[3 * T], E1 = M.Corner[3 * T + 1] - A, E2 = M.Corner[3 * T + 2] - A;
					const V3 P = Cross(R.D, E2);
					const float Det = Dot(E1, P);
					if (std::fabs(Det) < 1e-30f) continue;
					const float Inv = 1.f / Det;
					const V3 Q0 = R.O - A;
					const float U = Dot(Q0, P) * Inv;
					if (U < -1e-6f || U > 1.000001f) continue;
					const V3 Q = Cross(Q0, E1);
					const float V = Dot(R.D, Q) * Inv;
					if (V < -1e-6f || U + V > 1.000001f) continue;
					const float Dist = Dot(E2, Q) * Inv;
					if (!(Dist > (float)From) || !(Dist < Far)) continue;
					if (bOpaqueOnly)
					{
						const int32_t Mat = S.SlotMat[I.MatBase + M.Slot[T]];
						if (Mat >= 0 && (S.MatFlags[Mat] & MatTranslucent)) continue;
					}
					if (Leave != LeaveNone && (Det < 0.f) == (Leave != LeaveFronts))
					{
						const int32_t Mat = S.SlotMat[I.MatBase + M.Slot[T]];
						const uint32_t Is = Mat >= 0 ? S.MatFlags[Mat] : 0;
						if (Leave == LeaveInkBacks ? (Is & MatFrontOnly) != 0 : !(Is & MatTwoSided)) continue;
					}
					Far = Dist;
					H = { Dist, Item, T, U, V, Det < 0.f };
				}
			});
			if (bAny && H.Item >= 0) { Far = -1.f; return; }
		}
	});
}

V3 FaceNormal(const Scene& S, const Hit& H)
{
	const Instance& I = S.Items[H.Item];
	const Mesh& M = S.Meshes[I.Mesh];
	const V3 A = M.Corner[3 * H.Tri];
	return Unit(Rotate(I.To, Cross(M.Corner[3 * H.Tri + 1] - A, M.Corner[3 * H.Tri + 2] - A)));      // (uniform scale)
}

V3 ShadingNormal(const Scene& S, const Hit& H)
{
	const Instance& I = S.Items[H.Item];
	const Mesh& M = S.Meshes[I.Mesh];
	if (!M.Normal) return FaceNormal(S, H);
	const int8_t* N = M.Normal + 9 * (size_t)H.Tri;
	const float W = 1.f - H.U - H.V;
	return Unit(Rotate(I.To, { W * N[0] + H.U * N[3] + H.V * N[6], W * N[1] + H.U * N[4] + H.V * N[7], W * N[2] + H.U * N[5] + H.V * N[8] }));
}

// ---- distances --------------------------------------------------------------------------------------------------------

/** Closest points of the segment P0-P1 and a triangle; returns the squared distance. */
float SegmentTriangle(V3 P0, V3 P1, V3 A, V3 B, V3 C, V3& OnSegment, V3& OnTriangle)
{
	float Best = FLT_MAX;
	const auto Take = [&](V3 S, V3 T)
	{
		const V3 D = S - T;
		const float L = Dot(D, D);
		if (L < Best) { Best = L; OnSegment = S; OnTriangle = T; }
	};
	const V3 D = P1 - P0;
	const auto Edge = [&](V3 E0, V3 E1)
	{
		const V3 E = E1 - E0, R = P0 - E0;
		const float Aa = Dot(D, D), Ee = Dot(E, E), F = Dot(E, R);
		float S, T;
		if (Aa <= 1e-12f) { S = 0.f; T = Ee > 1e-12f ? std::clamp(F / Ee, 0.f, 1.f) : 0.f; }
		else
		{
			const float Cc = Dot(D, R);
			if (Ee <= 1e-12f) { T = 0.f; S = std::clamp(-Cc / Aa, 0.f, 1.f); }
			else
			{
				const float Bb = Dot(D, E), Den = Aa * Ee - Bb * Bb;
				S = Den > 1e-9f * Aa * Ee ? std::clamp((Bb * F - Cc * Ee) / Den, 0.f, 1.f) : 0.f;
				T = (Bb * S + F) / Ee;
				if (T < 0.f) { T = 0.f; S = std::clamp(-Cc / Aa, 0.f, 1.f); }
				else if (T > 1.f) { T = 1.f; S = std::clamp((Bb - Cc) / Aa, 0.f, 1.f); }
			}
		}
		Take(P0 + D * S, E0 + E * T);
	};
	Edge(A, B);
	Edge(B, C);
	Edge(C, A);
	const V3 N = Cross(B - A, C - A);
	const float NN = Dot(N, N);
	if (NN > 0.f)
	{
		const auto Inside = [&](V3 P) { return Dot(Cross(B - A, P - A), N) >= 0.f && Dot(Cross(C - B, P - B), N) >= 0.f && Dot(Cross(A - C, P - C), N) >= 0.f; };
		const float H0 = Dot(P0 - A, N), H1 = Dot(P1 - A, N);
		const V3 Q0 = P0 - N * (H0 / NN), Q1 = P1 - N * (H1 / NN);
		if (Inside(Q0)) Take(P0, Q0);
		if (Inside(Q1)) Take(P1, Q1);
		if ((H0 < 0.f) != (H1 < 0.f))
		{
			const V3 X = P0 + D * (H0 / (H0 - H1));
			if (Inside(X)) Take(X, X);
		}
	}
	return Best;
}

inline float BoxBox(const Node& N, const Box& B)
{
	const float X = std::max({ 0.f, N.Lo.X - B.Hi.X, B.Lo.X - N.Hi.X }), Y = std::max({ 0.f, N.Lo.Y - B.Hi.Y, B.Lo.Y - N.Hi.Y }),
		Z = std::max({ 0.f, N.Lo.Z - B.Hi.Z, B.Lo.Z - N.Hi.Z });
	return X * X + Y * Y + Z * Z;
}

struct Near
{
	float Dist = FLT_MAX;                  // cm, from the segment
	int32_t Item = -1, Tri = -1;
	D3 OnSegment{}, OnTriangle{};
};

/** The surface nearest to a segment, within Reach. */
void Closest(const Scene& S, D3 A, D3 B, float Reach, uint32_t Mask, Near& Out)
{
	if (S.Nodes.empty()) return;
	Out.Dist = Reach;
	Box World;
	World.Add(V3{ (float)A.X, (float)A.Y, (float)A.Z });
	World.Add(V3{ (float)B.X, (float)B.Y, (float)B.Z });
	int32_t Stack[128];
	int Top = 0;
	Stack[Top++] = 0;
	while (Top)
	{
		const Node& N = S.Nodes[Stack[--Top]];
		if (BoxBox(N, World) > Out.Dist * Out.Dist) continue;
		if (N.Count == 0 && N.First) { if (Top < 126) { Stack[Top++] = N.First; Stack[Top++] = N.First + 1; } continue; }
		for (int32_t K = N.First; K < N.First + N.Count; ++K)
		{
			const int32_t Item = S.Order[K];
			const Instance& I = S.Items[Item];
			if (!(I.Mask & Mask)) continue;
			const Mesh& M = S.Meshes[I.Mesh];
			const V3 P0 = Rotate(I.From, { (float)(A.X - I.Pos[0]), (float)(A.Y - I.Pos[1]), (float)(A.Z - I.Pos[2]) });
			const V3 P1 = Rotate(I.From, { (float)(B.X - I.Pos[0]), (float)(B.Y - I.Pos[1]), (float)(B.Z - I.Pos[2]) });
			Box L;
			L.Add(P0);
			L.Add(P1);
			// (an unevenly scaled mesh is measured in the world, relative to the item; Best then only bounds the search)
			const V3 W0{ (float)(A.X - I.Pos[0]), (float)(A.Y - I.Pos[1]), (float)(A.Z - I.Pos[2]) };
			const V3 W1{ (float)(B.X - I.Pos[0]), (float)(B.Y - I.Pos[1]), (float)(B.Z - I.Pos[2]) };
			float Best = Out.Dist / I.Scale;
			int32_t Todo[128];
			int Left = 0;
			Todo[Left++] = 0;
			while (Left)
			{
				const Node& Q = M.Nodes[Todo[--Left]];
				if (BoxBox(Q, L) > Best * Best) continue;
				if (Q.Count == 0 && Q.First) { if (Left < 126) { Todo[Left++] = Q.First; Todo[Left++] = Q.First + 1; } continue; }
				for (int32_t T = Q.First; T < Q.First + Q.Count; ++T)
				{
					V3 OnS, OnT;
					const V3* C = &M.Corner[3 * T];
					const float Dd = I.bEven ? SegmentTriangle(P0, P1, C[0], C[1], C[2], OnS, OnT)
						: SegmentTriangle(W0, W1, Rotate(I.To, C[0]), Rotate(I.To, C[1]), Rotate(I.To, C[2]), OnS, OnT);
					const float Dist = std::sqrt(Dd) * (I.bEven ? I.Scale : 1.f);
					if (Dist >= Out.Dist) continue;
					Out.Dist = Dist;
					Best = Dist / I.Scale;
					Out.Item = Item;
					Out.Tri = T;
					const V3 Ws = I.bEven ? Rotate(I.To, OnS) : OnS, Wt = I.bEven ? Rotate(I.To, OnT) : OnT;
					Out.OnSegment = { Ws.X + I.Pos[0], Ws.Y + I.Pos[1], Ws.Z + I.Pos[2] };
					Out.OnTriangle = { Wt.X + I.Pos[0], Wt.Y + I.Pos[1], Wt.Z + I.Pos[2] };
				}
			}
		}
	}
	if (Out.Item < 0) Out.Dist = FLT_MAX;
}

void Parallel(int64_t N, int64_t Grain, int Threads, const std::function<void(int64_t, int64_t)>& Do)
{
	if (Threads <= 0) Threads = std::max(1, (int)std::thread::hardware_concurrency());
	Threads = (int)std::min<int64_t>(Threads, (N + Grain - 1) / std::max<int64_t>(Grain, 1));
	if (Threads <= 1) { Do(0, N); return; }
	std::atomic<int64_t> Next{ 0 };
	std::vector<std::thread> Pool;
	for (int I = 0; I < Threads; ++I) Pool.emplace_back([&]
	{
		for (int64_t At0; (At0 = Next.fetch_add(Grain)) < N;) Do(At0, std::min(N, At0 + Grain));
	});
	for (std::thread& T : Pool) T.join();
}
} // namespace

// ---- interface --------------------------------------------------------------------------------------------------------

EXPORT int32_t wk_version() { return 1; }

/** Builds a mesh block. First call with Out == null: returns the size to allocate; the tree is kept for the second call
 *  of the same thread. Normals, Uvs, Colours: per corner, or null. */
EXPORT int64_t wk_mesh_build(const float* Corners, int32_t Tris, const uint16_t* Slots, int32_t NumSlots, const int8_t* Normals,
	const float* Uvs, const uint8_t* Colours, uint8_t* Out)
{
	static thread_local std::vector<int32_t> Order;
	static thread_local std::vector<Node> Nodes;
	const V3* C = reinterpret_cast<const V3*>(Corners);
	if (!Out)
	{
		std::vector<Box> Bounds((size_t)Tris);
		Order.resize((size_t)Tris);
		for (int32_t T = 0; T < Tris; ++T)
		{
			Order[T] = T;
			for (int K = 0; K < 3; ++K) Bounds[T].Add(C[3 * (size_t)T + K]);
		}
		BuildTree(Bounds, Order, Nodes, LeafSize);
	}
	Header H{ Magic, 1, Tris, (int32_t)Nodes.size(), NumSlots, 0, 0, 0, 0, 0, 0, 0, 0, 0 };
	int64_t At0 = 128;
	const auto Put = [&At0](int64_t Bytes) { const int64_t Here = At0; At0 = (At0 + Bytes + 63) / 64 * 64; return Here; };
	H.OffCorners = Put(36LL * Tris);
	H.OffNodes = Put(32LL * (int64_t)Nodes.size());
	H.OffIds = Put(4LL * Tris);
	H.OffSlots = Put(2LL * Tris);
	if (Normals) H.OffNormals = Put(9LL * Tris);
	if (Uvs) H.OffUvs = Put(24LL * Tris);
	if (Colours) H.OffColours = Put(12LL * Tris);
	H.Size = At0;
	if (!Out) return H.Size;
	std::memcpy(Out, &H, sizeof(H));
	std::memcpy(Out + H.OffNodes, Nodes.data(), 32 * Nodes.size());
	for (int32_t T = 0; T < Tris; ++T)
	{
		const size_t From = (size_t)Order[T], To = (size_t)T;
		std::memcpy(Out + H.OffCorners + 36 * To, C + 3 * From, 36);
		std::memcpy(Out + H.OffIds + 4 * To, &Order[T], 4);
		std::memcpy(Out + H.OffSlots + 2 * To, Slots + From, 2);
		if (Normals) std::memcpy(Out + H.OffNormals + 9 * To, Normals + 9 * From, 9);
		if (Uvs) std::memcpy(Out + H.OffUvs + 24 * To, Uvs + 6 * From, 24);
		if (Colours) std::memcpy(Out + H.OffColours + 12 * To, Colours + 12 * From, 12);
	}
	return H.Size;
}

/** Meshes: blocks, which must stay alive. Transforms: 12 doubles per item: position, then the three scaled axes.
 *  MatBase: item -> where its slots start in SlotMat (material per slot, -1: none). */
EXPORT void* wk_scene_new(const uint8_t* const* Blocks, int32_t NumMeshes, const int32_t* ItemMesh, const uint32_t* ItemMask,
	const double* Transforms, const int32_t* MatBase, int32_t NumItems, const int32_t* SlotMat, int32_t NumSlotMat,
	const uint32_t* MatFlags, int32_t NumMats)
{
	Scene* S = new Scene;
	for (int32_t I = 0; I < NumMeshes; ++I) S->Meshes.push_back(View(Blocks[I]));
	S->SlotMat.assign(SlotMat, SlotMat + NumSlotMat);
	S->MatFlags.assign(MatFlags, MatFlags + NumMats);
	S->Items.resize((size_t)NumItems);
	std::vector<Box> Bounds((size_t)NumItems);
	for (int32_t I = 0; I < NumItems; ++I)
	{
		Instance& It = S->Items[I];
		const double* X = Transforms + 12 * (size_t)I;
		It.Mesh = ItemMesh[I];
		It.Mask = ItemMask[I];
		It.MatBase = MatBase[I];
		std::memcpy(It.Pos, X, 24);
		const double* M = X + 3;
		const double Det = M[0] * (M[4] * M[8] - M[5] * M[7]) - M[1] * (M[3] * M[8] - M[5] * M[6]) + M[2] * (M[3] * M[7] - M[4] * M[6]);
		const double Inv = std::fabs(Det) > 1e-30 ? 1.0 / Det : 0.0;
		const double F[9] = { M[4] * M[8] - M[5] * M[7], M[2] * M[7] - M[1] * M[8], M[1] * M[5] - M[2] * M[4],
			M[5] * M[6] - M[3] * M[8], M[0] * M[8] - M[2] * M[6], M[2] * M[3] - M[0] * M[5],
			M[3] * M[7] - M[4] * M[6], M[1] * M[6] - M[0] * M[7], M[0] * M[4] - M[1] * M[3] };
		It.Scale = FLT_MAX;
		float Largest = 0.f;
		for (int K = 0; K < 9; ++K) { It.To[K] = (float)M[K]; It.From[K] = (float)(F[K] * Inv); }
		for (int K = 0; K < 3; ++K)
		{
			const float L = Length({ It.To[3 * K], It.To[3 * K + 1], It.To[3 * K + 2] });
			It.Scale = std::min(It.Scale, L);
			Largest = std::max(Largest, L);
		}
		It.Scale = std::max(It.Scale, 1e-6f);
		It.bEven = Largest <= It.Scale * 1.0001f;
		const Mesh& Me = S->Meshes[It.Mesh];
		if (Me.H->Tris == 0) { Bounds[I].Add(V3{ (float)X[0], (float)X[1], (float)X[2] }); continue; }
		for (int K = 0; K < 8; ++K)
		{
			const Node& R = Me.Nodes[0];
			const V3 P = Rotate(It.To, { K & 1 ? R.Hi.X : R.Lo.X, K & 2 ? R.Hi.Y : R.Lo.Y, K & 4 ? R.Hi.Z : R.Lo.Z });
			// (a float at 3 km has a step of 0.03 cm)
			for (float E : { -0.05f, 0.05f }) Bounds[I].Add(V3{ (float)(P.X + X[0]) + E, (float)(P.Y + X[1]) + E, (float)(P.Z + X[2]) + E });
		}
	}
	for (int32_t I = 0; I < NumItems; ++I) if (S->Meshes[S->Items[I].Mesh].H->Tris > 0) S->Order.push_back(I);
	if (!S->Order.empty()) BuildTree(Bounds, S->Order, S->Nodes, 2);
	return S;
}

EXPORT void wk_scene_free(void* S) { delete static_cast<Scene*>(S); }

/** World bounds of every item: lo, hi (6 floats). */
EXPORT void wk_scene_bounds(const void* Handle, float* Out)
{
	const Scene& S = *static_cast<const Scene*>(Handle);
	for (size_t I = 0; I < S.Items.size(); ++I)
	{
		const Instance& It = S.Items[I];
		const Node& R = S.Meshes[It.Mesh].Nodes[0];
		Box B;
		for (int K = 0; K < 8; ++K) B.Add(Rotate(It.To, { K & 1 ? R.Hi.X : R.Lo.X, K & 2 ? R.Hi.Y : R.Lo.Y, K & 4 ? R.Hi.Z : R.Lo.Z }));
		for (int K = 0; K < 3; ++K) { Out[6 * I + K] = (float)(At(B.Lo, K) + It.Pos[K]); Out[6 * I + 3 + K] = (float)(At(B.Hi, K) + It.Pos[K]); }
	}
}

/** N rays. Flags: 1 = through translucent surfaces, 2 = any hit will do, 4 / 8 = through the backs / fronts of one-sided ones. Skip: item each ray ignores, or null.
 *  Distance (inf: nothing), Item (-1), Tri (the number in the file), Normal (face, out of the surface), Slot, Back. */
EXPORT void wk_rays(const void* Handle, int64_t N, const double* Origin, const double* Dir, const double* Far, const int32_t* Skip,
	uint32_t Mask, uint32_t Flags, int32_t Threads, double* Distance, int32_t* Item, int32_t* Tri, float* Normal, int32_t* Slot, uint8_t* Back)
{
	const Scene& S = *static_cast<const Scene*>(Handle);
	Parallel(N, 256, Threads, [&](int64_t A, int64_t B)
	{
		for (int64_t I = A; I < B; ++I)
		{
			const D3 O{ Origin[3 * I], Origin[3 * I + 1], Origin[3 * I + 2] }, D{ Dir[3 * I], Dir[3 * I + 1], Dir[3 * I + 2] };
			Hit H;
			H.T = Far[I];
			Trace(S, O, D, 0.0, Mask, Flags & 1, Flags & 2, H, Flags & 4 ? LeaveBacks : Flags & 8 ? LeaveFronts : LeaveNone, Skip ? Skip[I] : -1);
			const bool bHit = H.Item >= 0;
			Distance[I] = bHit ? H.T : HUGE_VAL;
			Item[I] = bHit ? H.Item : -1;
			Tri[I] = Slot[I] = -1;
			Back[I] = bHit && H.Back;
			V3 Nm{ 0.f, 0.f, 0.f };
			if (bHit)
			{
				const Mesh& M = S.Meshes[S.Items[H.Item].Mesh];
				Tri[I] = M.Id[H.Tri];
				Slot[I] = M.Slot[H.Tri];
				Nm = FaceNormal(S, H);
			}
			std::memcpy(Normal + 3 * I, &Nm, 12);
		}
	});
}

/** The surface nearest to each segment A-B within Reach (inf: none): distance, item, triangle, both points. A capsule of
 *  radius r whose middle line is A-B overlaps the world where the distance is below r. */
EXPORT void wk_closest(const void* Handle, int64_t N, const double* A, const double* B, const float* Reach, uint32_t Mask, int32_t Threads,
	double* Distance, int32_t* Item, int32_t* Tri, double* OnSegment, double* OnSurface)
{
	const Scene& S = *static_cast<const Scene*>(Handle);
	Parallel(N, 64, Threads, [&](int64_t From, int64_t To)
	{
		for (int64_t I = From; I < To; ++I)
		{
			Near R;
			Closest(S, { A[3 * I], A[3 * I + 1], A[3 * I + 2] }, { B[3 * I], B[3 * I + 1], B[3 * I + 2] }, Reach[I], Mask, R);
			Distance[I] = R.Item < 0 ? HUGE_VAL : R.Dist;
			Item[I] = R.Item;
			Tri[I] = R.Item < 0 ? -1 : S.Meshes[S.Items[R.Item].Mesh].Id[R.Tri];
			std::memcpy(OnSegment + 3 * I, &R.OnSegment, 24);
			std::memcpy(OnSurface + 3 * I, &R.OnTriangle, 24);
		}
	});
}

/** One pixel of a picture. */
struct Pixel
{
	float Depth;                           // cm along the ray, 0: sky
	float Normal[3];                       // shading normal
	float Uv[2];
	float Colour[4];                       // vertex colour, or 1
	int32_t Item, Mat, Tri;
	float Second;                          // cm behind it to the next surface of another item or material (only up to 5 cm)
	int32_t SecondMat;
	float Glass;                           // share of the light that translucent surfaces in front left over (0.6 each)
	uint32_t Flags;                        // 1: seen from behind although one-sided, 2: in shadow, 4: z-fights with Second
};
static_assert(sizeof(Pixel) == 68);

/** A picture W x H from Eye. Axes: forward, right, up (unit). TanX: half width at distance 1. Sun: direction to the sun, or
 *  null for no shadows. ZFight: cm within which two parallel surfaces of different material are said to fight. */
EXPORT void wk_picture(const void* Handle, const double* Eye, const double* Axes, double TanX, int32_t W, int32_t H, uint32_t Mask,
	const double* Sun, float ZFight, int32_t Threads, Pixel* Out)
{
	const Scene& S = *static_cast<const Scene*>(Handle);
	const D3 O{ Eye[0], Eye[1], Eye[2] };
	const double TanY = TanX * H / W;
	Parallel(H, 4, Threads, [&](int64_t A, int64_t B)
	{
		for (int64_t Y = A; Y < B; ++Y) for (int32_t X = 0; X < W; ++X)
		{
			Pixel& P = Out[Y * W + X];
			std::memset(&P, 0, sizeof(P));
			P.Item = P.Mat = P.Tri = P.SecondMat = -1;
			P.Glass = 1.f;
			P.Second = FLT_MAX;
			const double Px = (2.0 * (X + 0.5) / W - 1.0) * TanX, Py = (1.0 - 2.0 * (double)(Y + 0.5) / H) * TanY;
			D3 D{ Axes[0] + Px * Axes[3] + Py * Axes[6], Axes[1] + Px * Axes[4] + Py * Axes[7], Axes[2] + Px * Axes[5] + Py * Axes[8] };
			const double L = std::sqrt(D.X * D.X + D.Y * D.Y + D.Z * D.Z);
			D = { D.X / L, D.Y / L, D.Z / L };
			const auto MatOf = [&S](const Hit& Q) { return S.SlotMat[S.Items[Q.Item].MatBase + S.Meshes[S.Items[Q.Item].Mesh].Slot[Q.Tri]]; };
			const auto Clear = [&](const Hit& Q) { const int32_t M = MatOf(Q); return M >= 0 && (S.MatFlags[M] & MatTranslucent); };
			Hit R;
			Trace(S, O, D, 1.0, Mask, false, false, R, LeaveInkBacks);
			if (R.Item >= 0 && Clear(R))
			{
				// (what is solid is looked for on its own: it may lie in the very plane of the glass)
				Hit G = R;
				R = Hit();
				Trace(S, O, D, 1.0, Mask, true, false, R, LeaveInkBacks);
				for (int Layers = 0; Layers < 24 && G.Item >= 0 && G.T <= R.T; ++Layers)
				{
					if (Clear(G)) P.Glass *= 0.6f;
					const double From = G.T + 0.01;
					G = Hit();
					G.T = R.T;
					Trace(S, O, D, From, Mask, false, false, G, LeaveInkBacks);
				}
			}
			const int32_t Mat = R.Item < 0 ? -1 : MatOf(R);
			if (R.Item < 0) continue;
			const Instance& I = S.Items[R.Item];
			const Mesh& M = S.Meshes[I.Mesh];
			P.Depth = (float)R.T;
			P.Item = R.Item;
			P.Mat = Mat;
			P.Tri = M.Id[R.Tri];
			const V3 Face = FaceNormal(S, R);
			V3 N = ShadingNormal(S, R);
			const bool bTwoSided = Mat >= 0 && (S.MatFlags[Mat] & MatTwoSided);
			if (R.Back) { N = N * -1.f; if (!bTwoSided) P.Flags |= 1; }
			std::memcpy(P.Normal, &N, 12);
			const float Wt = 1.f - R.U - R.V;
			if (M.Uv) for (int K = 0; K < 2; ++K) P.Uv[K] = Wt * M.Uv[6 * (size_t)R.Tri + K] + R.U * M.Uv[6 * (size_t)R.Tri + 2 + K] + R.V * M.Uv[6 * (size_t)R.Tri + 4 + K];
			for (int K = 0; K < 4; ++K) P.Colour[K] = M.Colour ? (Wt * M.Colour[12 * (size_t)R.Tri + K] + R.U * M.Colour[12 * (size_t)R.Tri + 4 + K] + R.V * M.Colour[12 * (size_t)R.Tri + 8 + K]) / 255.f : 1.f;

			// what lies right behind it: a different surface in the same plane flickers against it
			if (ZFight > 0.f)
			{
				const double Slant = std::max(0.05, std::fabs(Face.X * D.X + Face.Y * D.Y + Face.Z * D.Z));
				const auto Judge = [&](const Hit& Q)
				{
					if (Q.Item < 0 || Q.T >= R.T + (double)P.Second / Slant) return;
					const int32_t Other = MatOf(Q);
					P.Second = std::max(0.f, (float)((Q.T - R.T) * Slant));
					P.SecondMat = Other;
					const bool bOtherSides = Other >= 0 && (S.MatFlags[Other] & MatTwoSided);
					if (P.Second <= ZFight && Other != Mat && std::fabs(Dot(Face, FaceNormal(S, Q))) > 0.999f && (!Q.Back || bOtherSides)) P.Flags |= 4;
				};
				// another item, which may be at exactly the same distance ...
				Hit Q;
				Q.T = R.T + 5.0 / Slant;
				Trace(S, O, D, R.T - 0.02, Mask, false, false, Q, LeaveInkBacks, R.Item);
				Judge(Q);
				// ... or another part of this one
				double Start = R.T;
				for (int Try = 0; Try < 4 && !(P.Flags & 4); ++Try)
				{
					Q = Hit();
					Q.T = R.T + 5.0 / Slant;
					Trace(S, O, D, std::nextafter((float)Start, FLT_MAX), Mask, false, false, Q, LeaveInkBacks);
					if (Q.Item != R.Item) break;
					if (MatOf(Q) != Mat) { Judge(Q); break; }
					Start = Q.T;
				}
			}
			if (Sun)
			{
				const double Lift = std::max(0.5, R.T * 1e-5);
				const float Side = R.Back ? -1.f : 1.f;
				Hit Sh;
				Trace(S, { O.X + D.X * R.T + Face.X * Side * Lift, O.Y + D.Y * R.T + Face.Y * Side * Lift, O.Z + D.Z * R.T + Face.Z * Side * Lift },
					{ Sun[0], Sun[1], Sun[2] }, 0.0, Mask, true, true, Sh, LeaveInkBacks);
				if (Sh.Item >= 0) P.Flags |= 2;
			}
		}
	});
}
