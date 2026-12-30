// The two hot loops of budget.py: which items the renderer would have to draw from a camera, and how many lamps reach
// every pixel. Lengths in cm; bounds and pictures come from kernel.cpp.

#include <algorithm>
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <vector>

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C"
#endif

/** Which of N boxes (lo, hi: 6 floats) a camera draws: within their draw distance (Cull, 0: any), in the view, and not
 *  hidden by the depth picture. That last test is Unreal's own (HZB): the box counts as hidden when its nearest corner lies
 *  behind the farthest depth on the screen rectangle it covers.
 *  Axes: forward, right, up. Depth: W x H, cm along the ray, 0 for the sky. */
EXPORT void wb_visible(int64_t N, const float* Bounds, const float* Cull, const double* Eye, const double* Axes, double TanX,
	int32_t W, int32_t H, const float* Depth, uint8_t* Out)
{
	const double TanY = TanX * H / W;
	// the farthest depth of 1, 2 x 2, 4 x 4 ... pixels
	struct Level { int32_t W, H; std::vector<float> Z; };
	std::vector<Level> Levels(1);
	Levels[0] = { W, H, std::vector<float>((size_t)W * H) };
	for (int32_t Y = 0; Y < H; ++Y) for (int32_t X = 0; X < W; ++X)
	{
		const float D = Depth[Y * W + X];
		const double Px = (2.0 * (X + 0.5) / W - 1.0) * TanX, Py = (1.0 - 2.0 * (Y + 0.5) / H) * TanY;
		Levels[0].Z[Y * W + X] = D > 0.f ? (float)(D / std::sqrt(1.0 + Px * Px + Py * Py)) : FLT_MAX;
	}
	while (Levels.back().W > 1 || Levels.back().H > 1)
	{
		const Level& A = Levels.back();
		Level B{ (A.W + 1) / 2, (A.H + 1) / 2, {} };
		B.Z.assign((size_t)B.W * B.H, 0.f);
		for (int32_t Y = 0; Y < A.H; ++Y) for (int32_t X = 0; X < A.W; ++X)
			B.Z[(Y / 2) * B.W + X / 2] = std::max(B.Z[(Y / 2) * B.W + X / 2], A.Z[Y * A.W + X]);
		Levels.push_back(std::move(B));
	}
	// inward normals of the view's sides
	double Side[4][3];
	const double Sx = 1.0 / TanX, Sy = 1.0 / TanY;
	for (int K = 0; K < 3; ++K)
	{
		Side[0][K] = Axes[K] + Sx * Axes[3 + K];
		Side[1][K] = Axes[K] - Sx * Axes[3 + K];
		Side[2][K] = Axes[K] + Sy * Axes[6 + K];
		Side[3][K] = Axes[K] - Sy * Axes[6 + K];
	}
	for (int64_t I = 0; I < N; ++I)
	{
		Out[I] = 0;
		double C[3], E[3], Far2 = 0.0;
		for (int K = 0; K < 3; ++K)
		{
			C[K] = 0.5 * ((double)Bounds[6 * I + K] + Bounds[6 * I + 3 + K]) - Eye[K];
			E[K] = 0.5 * ((double)Bounds[6 * I + 3 + K] - Bounds[6 * I + K]);
			Far2 += C[K] * C[K];
		}
		if (Cull[I] > 0.f && Far2 > (double)Cull[I] * Cull[I]) continue;
		const auto Reach = [&](const double* P) { return C[0] * P[0] + C[1] * P[1] + C[2] * P[2] + E[0] * std::fabs(P[0]) + E[1] * std::fabs(P[1]) + E[2] * std::fabs(P[2]); };
		if (Reach(Axes) <= 0.0 || Reach(Side[0]) <= 0.0 || Reach(Side[1]) <= 0.0 || Reach(Side[2]) <= 0.0 || Reach(Side[3]) <= 0.0) continue;
		double Near = DBL_MAX, X0 = DBL_MAX, X1 = -DBL_MAX, Y0 = DBL_MAX, Y1 = -DBL_MAX;
		for (int K = 0; K < 8; ++K)
		{
			const double P[3] = { C[0] + (K & 1 ? E[0] : -E[0]), C[1] + (K & 2 ? E[1] : -E[1]), C[2] + (K & 4 ? E[2] : -E[2]) };
			const double Z = P[0] * Axes[0] + P[1] * Axes[1] + P[2] * Axes[2];
			Near = std::min(Near, Z);
			if (Near < 5.0) break;
			const double X = (P[0] * Axes[3] + P[1] * Axes[4] + P[2] * Axes[5]) / Z * Sx, Y = (P[0] * Axes[6] + P[1] * Axes[7] + P[2] * Axes[8]) / Z * Sy;
			X0 = std::min(X0, X); X1 = std::max(X1, X); Y0 = std::min(Y0, Y); Y1 = std::max(Y1, Y);
		}
		if (Near < 5.0) { Out[I] = 1; continue; }        // the camera stands in the box
		const auto Pixel = [](double V, int32_t Size) { return (int32_t)std::clamp(std::floor(V), 0.0, Size - 1.0); };
		int32_t A = Pixel((X0 + 1) * 0.5 * W - 0.5, W), B = Pixel((X1 + 1) * 0.5 * W + 0.5, W);
		int32_t T = Pixel((1 - Y1) * 0.5 * H - 0.5, H), U = Pixel((1 - Y0) * 0.5 * H + 0.5, H);
		size_t L = 0;
		while (L + 1 < Levels.size() && (B - A > 2 || U - T > 2)) { A >>= 1; B >>= 1; T >>= 1; U >>= 1; ++L; }
		const Level& Z = Levels[L];
		float Farthest = 0.f;
		for (int32_t Y = T; Y <= U; ++Y) for (int32_t X = A; X <= B; ++X) Farthest = std::max(Farthest, Z.Z[Y * Z.W + X]);
		Out[I] = Near <= Farthest * 1.001 + 1.0;
	}
}

/** How many lamps reach each of N points (NaN: no surface). Lamp: position, direction, radius, cosine of the outer cone (-2: all
 *  round). Kind: bit 1 burns at night only, bit 2 casts shadows. Count: per point by day, by night, with shadows.
 *  Reaches: per lamp whether it lights any point. */
EXPORT void wb_lights(int64_t N, const double* Point, int64_t Lamps, const double* Lamp, const uint8_t* Kind, int32_t* Count, uint8_t* Reaches)
{
	std::fill(Count, Count + 3 * N, 0);
	constexpr int64_t Tile = 32;
	const int64_t Tiles = (N + Tile - 1) / Tile;
	std::vector<double> Box((size_t)Tiles * 6);
	for (int64_t T = 0; T < Tiles; ++T)
	{
		double* B = &Box[6 * T];
		for (int K = 0; K < 3; ++K) { B[K] = DBL_MAX; B[3 + K] = -DBL_MAX; }
		for (int64_t I = T * Tile; I < std::min(N, (T + 1) * Tile); ++I) if (Point[3 * I] == Point[3 * I])
			for (int K = 0; K < 3; ++K) { B[K] = std::min(B[K], Point[3 * I + K]); B[3 + K] = std::max(B[3 + K], Point[3 * I + K]); }
	}
	for (int64_t L = 0; L < Lamps; ++L)
	{
		const double* P = Lamp + 8 * L;
		const double R2 = P[6] * P[6];
		Reaches[L] = 0;
		for (int64_t T = 0; T < Tiles; ++T)
		{
			const double* B = &Box[6 * T];
			double Away = 0.0;
			for (int K = 0; K < 3; ++K) { const double D = std::max({ 0.0, B[K] - P[K], P[K] - B[3 + K] }); Away += D * D; }
			if (!(Away < R2)) continue;
			for (int64_t I = T * Tile; I < std::min(N, (T + 1) * Tile); ++I)
			{
				const double X = Point[3 * I] - P[0], Y = Point[3 * I + 1] - P[1], Z = Point[3 * I + 2] - P[2], D2 = X * X + Y * Y + Z * Z;
				if (!(D2 < R2) || X * P[3] + Y * P[4] + Z * P[5] < P[7] * std::sqrt(D2)) continue;
				Reaches[L] = 1;
				if (!(Kind[L] & 1)) ++Count[3 * I];
				++Count[3 * I + 1];
				if (Kind[L] & 2) ++Count[3 * I + 2];
			}
		}
	}
}
