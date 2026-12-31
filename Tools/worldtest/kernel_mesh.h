// A mesh as kernel.cpp reads it: a block of memory (Header) with the triangles and their tree, and what builds one. The
// blocks are kept in files by the content of this header (island.py): whatever changes them belongs in here.
#pragma once

#include <algorithm>
#include <atomic>
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <emmintrin.h>
#include <functional>
#include <thread>
#include <utility>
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

/** Splits Order[First, First + Count) by the binned surface area heuristic until the leaves are small. Below MaxUneven levels
 *  it halves instead, so no tree is deeper than MaxUneven + 31: the stacks of all who walk a tree (96 and up) always suffice. */
constexpr int MaxUneven = 60;
void BuildTree(const std::vector<Box>& Bounds, std::vector<int32_t>& Order, std::vector<Node>& Nodes, int Leaf)
{
	std::vector<V3> Centre(Bounds.size());
	for (size_t I = 0; I < Bounds.size(); ++I) Centre[I] = (Bounds[I].Lo + Bounds[I].Hi) * 0.5f;
	Nodes.clear();
	Nodes.push_back({ {}, 0, {}, (int32_t)Order.size() });
	std::vector<std::pair<int32_t, int32_t>> Open{ { 0, 0 } };       // (node, its depth)
	while (!Open.empty())
	{
		const auto [At0, Depth] = Open.back();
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
		for (int Axis = 0; Axis < 3 && Depth < MaxUneven; ++Axis)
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
		if (BestAxis < 0) Mid = First + Count / 2;       // all in one place, or too deep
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
		Open.push_back({ Kid, Depth + 1 });
		Open.push_back({ Kid + 1, Depth + 1 });
	}
}
} // namespace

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
