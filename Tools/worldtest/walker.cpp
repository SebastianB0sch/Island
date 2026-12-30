// A character that walks the island without the engine: an upright capsule after Unreal's CharacterMovementComponent - swept
// moves, sliding along walls, StepUp, FindFloor, falling, jumping, landing - on the triangles of kernel.cpp, and the
// graph of everywhere it can stand and get to from there.
//
// walker.py builds this into a shared library. A body is placed by its FEET everywhere outside this file; inside it is its
// centre. Like the engine it floats some 2 cm over the floor, triangles block from both sides, and a hull's inside is solid.
//
// Left out on purpose: acceleration (a move starts at full speed), moving floors, other pawns, swimming.

#include "kernel.cpp"

namespace
{
struct Body
{
	float Radius, Half;                    // of the capsule: Half includes the caps
	float Step, CosWalk;                   // MaxStepHeight, cosine of the steepest walkable floor
	float Gravity, Jump, Speed;            // cm/s2 (positive), cm/s, cm/s
	float Air;                             // cm/s2 a falling body is steered with: AirControl x MaxAcceleration
};
constexpr float Touch = 0.1f;              // a sweep stops this far from the surface
constexpr float FloorGap = 2.f;            // a walker floats this high (UE: 1.9 .. 2.4)
constexpr float FloorMax = 2.4f;
constexpr float EdgeTolerance = 0.15f;     // SWEEP_EDGE_REJECT_DISTANCE
constexpr float Stride = 12.f;             // cm of one walking move (a frame at a jog)
constexpr float Chest = 13.f;             // cm round its middle in which something solid is no brushing past
constexpr float Bottomless = 15000.f;      // a fall this deep has no end

struct Face { V3 A, B, C, N, Lo, Hi; int32_t Item, Slot; };

struct Contact
{
	float T = FLT_MAX;
	V3 N{}, Surface{}, P{};                // from the surface to the capsule; normal of the face, on the same side; where
	int32_t Item = -1;
	bool bHit() const { return Item >= 0; }
};

/** The triangles in a box, in the world relative to Origin. */
struct Around
{
	D3 Origin{};
	std::vector<Face> Faces;
	Box Bounds;

	void Gather(const Scene& S, uint32_t Mask, const uint8_t* SolidMat, V3 Lo, V3 Hi)
	{
		Faces.clear();
		Bounds = { Lo, Hi };
		if (S.Nodes.empty()) return;
		const Box World{ { (float)(Origin.X + Lo.X), (float)(Origin.Y + Lo.Y), (float)(Origin.Z + Lo.Z) },
			{ (float)(Origin.X + Hi.X), (float)(Origin.Y + Hi.Y), (float)(Origin.Z + Hi.Z) } };
		int32_t Stack[128];
		int Top = 0;
		Stack[Top++] = 0;
		while (Top)
		{
			const Node& N = S.Nodes[Stack[--Top]];
			if (BoxBox(N, World) > 0.f) continue;
			if (N.Count == 0 && N.First) { Stack[Top++] = N.First; Stack[Top++] = N.First + 1; continue; }
			for (int32_t K = N.First; K < N.First + N.Count; ++K) if (S.Items[S.Order[K]].Mask & Mask) GatherItem(S, S.Order[K], SolidMat);
		}
	}

	void GatherItem(const Scene& S, int32_t Item, const uint8_t* SolidMat)
	{
		const Instance& I = S.Items[Item];
		const Mesh& M = S.Meshes[I.Mesh];
		const V3 Shift{ (float)(I.Pos[0] - Origin.X), (float)(I.Pos[1] - Origin.Y), (float)(I.Pos[2] - Origin.Z) };
		Box L;
		for (int K = 0; K < 8; ++K) L.Add(Rotate(I.From, V3{ K & 1 ? Bounds.Hi.X : Bounds.Lo.X, K & 2 ? Bounds.Hi.Y : Bounds.Lo.Y, K & 4 ? Bounds.Hi.Z : Bounds.Lo.Z } - Shift));
		int32_t Stack[128];
		int Top = 0;
		Stack[Top++] = 0;
		while (Top)
		{
			const Node& N = M.Nodes[Stack[--Top]];
			if (BoxBox(N, L) > 0.f) continue;
			if (N.Count == 0 && N.First) { Stack[Top++] = N.First; Stack[Top++] = N.First + 1; continue; }
			for (int32_t T = N.First; T < N.First + N.Count; ++T)
			{
				if (SolidMat)
				{
					const int32_t Mat = S.SlotMat[I.MatBase + M.Slot[T]];
					if (Mat >= 0 && !SolidMat[Mat]) continue;
				}
				Face F;
				F.A = Rotate(I.To, M.Corner[3 * T]) + Shift;
				F.B = Rotate(I.To, M.Corner[3 * T + 1]) + Shift;
				F.C = Rotate(I.To, M.Corner[3 * T + 2]) + Shift;
				Box B;
				B.Add(F.A); B.Add(F.B); B.Add(F.C);
				if (Apart(B.Lo, B.Hi, Bounds.Lo, Bounds.Hi)) continue;
				F.N = Unit(Cross(F.B - F.A, F.C - F.A));
				if (F.N.X == 0.f && F.N.Y == 0.f && F.N.Z == 0.f) continue;
				F.Lo = B.Lo; F.Hi = B.Hi; F.Item = Item; F.Slot = M.Slot[T];
				Faces.push_back(F);
			}
		}
	}

	static bool Apart(V3 ALo, V3 AHi, V3 BLo, V3 BHi)
	{
		return ALo.X > BHi.X || AHi.X < BLo.X || ALo.Y > BHi.Y || AHi.Y < BLo.Y || ALo.Z > BHi.Z || AHi.Z < BLo.Z;
	}
	void Select(V3 Lo, V3 Hi, std::vector<Face>& Out) const
	{
		Out.clear();
		for (const Face& F : Faces) if (!Apart(F.Lo, F.Hi, Lo, Hi)) Out.push_back(F);
	}
};

/** Sweeps the capsule with centre C along D (unit) for L cm. Two convex bodies that a plane parts by a gap cannot meet
 *  before the motion has closed that gap, so each triangle takes a few steps. A capsule may always leave what it is in. */
Contact Sweep(const std::vector<Face>& Faces, V3 C, float Radius, float Half, V3 D, float L)
{
	const float Rod = std::max(0.f, Half - Radius);
	const V3 E = C + D * L, R{ Radius + 0.2f, Radius + 0.2f, Half + 0.2f };
	const V3 Lo = V3{ std::min(C.X, E.X), std::min(C.Y, E.Y), std::min(C.Z, E.Z) } - R, Hi = V3{ std::max(C.X, E.X), std::max(C.Y, E.Y), std::max(C.Z, E.Z) } + R;
	Contact Best;
	float BestFacing = 0.f;
	for (const Face& F : Faces)
	{
		if (Around::Apart(F.Lo, F.Hi, Lo, Hi)) continue;
		const float Off = Dot(C - F.A, F.N), Fall0 = Dot(D, F.N) * L, Thick = Radius + Rod * std::fabs(F.N.Z) + 0.2f;
		if (std::min(Off, Off + Fall0) > Thick || std::max(Off, Off + Fall0) < -Thick) continue;       // (wholly on one side of its plane)
		// (along its plane, clear of it: else a body in a corner hangs on the seams between the triangles of the wall)
		if (std::fabs(Off) > Thick - 0.22f && (Off > 0.f ? Fall0 : -Fall0) >= -1e-3f * L) continue;
		float T = 0.f;
		for (int Try = 0; Try < 32; ++Try)
		{
			const V3 P = C + D * T;
			V3 On, At0;
			const float Dist = std::sqrt(SegmentTriangle(P - V3{ 0.f, 0.f, Rod }, P + V3{ 0.f, 0.f, Rod }, F.A, F.B, F.C, On, At0));
			V3 N = Dist > 1e-3f ? (On - At0) * (1.f / Dist) : F.N * (Dot(P - F.A, F.N) >= 0.f ? 1.f : -1.f);
			const float Gap = Dist - Radius, Closing = -Dot(D, N);
			if (Closing <= 1e-4f) break;
			if (Gap <= Touch)
			{
				// (of the faces that meet at an edge, the one that faces the motion most: FindGeomOpposingNormal)
				const V3 Side = F.N * (Dot(F.N, N) >= -1e-3f ? 1.f : -1.f);
				const float Facing = -Dot(D, Side);
				if (T < Best.T - 0.05f || (T < Best.T + 0.05f && Facing > BestFacing + 1e-3f))
				{
					const float Keep = std::min(T, Best.T);
					Best = { Keep, N, Side, At0, F.Item };
					BestFacing = Facing;
				}
				break;
			}
			T += std::max(Gap - 0.5f * Touch, 0.01f) / Closing;
			if (T > L || T > Best.T + 0.05f) break;
		}
	}
	return Best;
}

/** How far the capsule is from the nearest face (negative: it overlaps), up to Reach. */
Contact Clearance(const std::vector<Face>& Faces, V3 C, float Radius, float Half, float Reach)
{
	const float Rod = std::max(0.f, Half - Radius);
	const V3 R{ Radius + Reach, Radius + Reach, Half + Reach };
	Contact Best;
	Best.T = Reach;
	for (const Face& F : Faces)
	{
		if (Around::Apart(F.Lo, F.Hi, C - R, C + R) || std::fabs(Dot(C - F.A, F.N)) > Radius + Best.T + Rod * std::fabs(F.N.Z)) continue;
		V3 On, At0;
		const float Dist = std::sqrt(SegmentTriangle(C - V3{ 0.f, 0.f, Rod }, C + V3{ 0.f, 0.f, Rod }, F.A, F.B, F.C, On, At0));
		if (Dist - Radius >= Best.T) continue;
		const V3 N = Dist > 1e-3f ? (On - At0) * (1.f / Dist) : F.N * (Dot(C - F.A, F.N) >= 0.f ? 1.f : -1.f);
		Best = { Dist - Radius, N, F.N * (Dot(F.N, N) >= 0.f ? 1.f : -1.f), At0, F.Item };
	}
	return Best;
}

/** The face under (or over) a point, within L. */
Contact Plumb(const std::vector<Face>& Faces, V3 P, float L, float Sign)
{
	Contact Best;
	Best.T = L;
	for (const Face& F : Faces)
	{
		if (P.X < F.Lo.X || P.X > F.Hi.X || P.Y < F.Lo.Y || P.Y > F.Hi.Y || std::fabs(F.N.Z) < 1e-4f) continue;
		const float D0 = (F.B.X - F.A.X) * (P.Y - F.A.Y) - (F.B.Y - F.A.Y) * (P.X - F.A.X);
		const float D1 = (F.C.X - F.B.X) * (P.Y - F.B.Y) - (F.C.Y - F.B.Y) * (P.X - F.B.X);
		const float D2 = (F.A.X - F.C.X) * (P.Y - F.C.Y) - (F.A.Y - F.C.Y) * (P.X - F.C.X);
		if (!((D0 >= 0.f && D1 >= 0.f && D2 >= 0.f) || (D0 <= 0.f && D1 <= 0.f && D2 <= 0.f))) continue;
		const float Z = F.A.Z - ((P.X - F.A.X) * F.N.X + (P.Y - F.A.Y) * F.N.Y) / F.N.Z, T = (Z - P.Z) * Sign;
		if (T < 0.f || T >= Best.T) continue;
		const float Up = F.N.Z * -Sign > 0.f ? 1.f : -1.f;
		Best = { T, F.N * Up, F.N * Up, { P.X, P.Y, Z }, F.Item };
	}
	return Best;
}

struct Floor { bool bWalkable = false; float Dist = FLT_MAX; V3 N{ 0.f, 0.f, 1.f }; int32_t Item = -1; };

struct Walker
{
	const Scene& S;
	uint32_t Mask;
	Body B;
	Around Air;                            // what is near
	std::vector<Face> Near;                // ... and what the present move can touch
	V3 C{};                                // centre, relative to Air.Origin
	Floor Ground;
	Contact Wall;                          // what stopped the last move
	float Fallen = 0.f;                    // cm of the deepest fall
	bool bVoid = false;
	double Best = 0.0;

	Walker(const Scene& InS, uint32_t InMask, const Body& InB) : S(InS), Mask(InMask), B(InB) {}

	bool Walkable(const Contact& H) const { return H.Surface.Z >= B.CosWalk; }

	/** Has everything the body can touch within Reach ready. */
	void Prepare(V3 Reach, bool bNear = true)
	{
		const V3 R = V3{ B.Radius + 1.f, B.Radius + 1.f, B.Half + 1.f } + Reach;
		const V3 Lo = C - R, Hi = C + R;
		const Box& G = Air.Bounds;
		if (Lo.X < G.Lo.X || Lo.Y < G.Lo.Y || Lo.Z < G.Lo.Z || Hi.X > G.Hi.X || Hi.Y > G.Hi.Y || Hi.Z > G.Hi.Z)
		{
			const V3 More{ 150.f, 150.f, 150.f };
			Air.Gather(S, Mask, nullptr, Lo - More, Hi + More);
		}
		if (bNear) Air.Select(Lo, Hi, Near);
	}

	/** Moves by Delta up to the first contact; returns it (T: the share of Delta that was done). */
	Contact Move(V3 Delta)
	{
		const float L = Length(Delta);
		if (L < 1e-5f) return {};
		Contact H = Sweep(Near, C, B.Radius, B.Half, Delta * (1.f / L), L);
		if (!H.bHit()) { C = C + Delta; return H; }
		C = C + Delta * (H.T / L);
		H.T /= L;
		return H;
	}

	/** Out of what the body overlaps a little (ResolvePenetration). False when it stays in. */
	bool Free(float Most)
	{
		const V3 From = C;
		for (int Try = 0; Try < 12; ++Try)
		{
			const Contact H = Clearance(Near, C, B.Radius, B.Half, 1.f);
			if (!H.bHit() || H.T > -0.02f) return true;
			C = C + H.N * (0.05f - H.T);
			if (Length(C - From) > Most) break;
		}
		return Clearance(Near, C, B.Radius, B.Half, 1.f).T > -0.3f;
	}

	/** FindFloor: a sweep down, on an edge the slimmer capsule, else a line. */
	Floor FindFloor() const
	{
		const float Reach = B.Step + FloorMax;
		Floor F;
		for (float R : { B.Radius, B.Radius - 1.f })
		{
			const Contact H = Sweep(Near, C, R, B.Half, { 0.f, 0.f, -1.f }, Reach);
			if (!H.bHit()) break;
			if (R == B.Radius) { F.Dist = H.T; F.N = H.Surface; F.Item = H.Item; }
			const float Out = std::hypot(H.P.X - C.X, H.P.Y - C.Y);
			if (Out > R - EdgeTolerance) continue;
			if (Walkable(H)) return { true, H.T, H.Surface, H.Item };
			break;
		}
		const Contact L = Plumb(Near, C, B.Half + Reach, -1.f);
		if (L.bHit() && Walkable(L)) return { true, std::min(L.T - B.Half, F.Dist), L.Surface, L.Item };
		return F;
	}

	void Settle()
	{
		Ground = FindFloor();
		if (!Ground.bWalkable || (Ground.Dist >= 1.9f && Ground.Dist <= FloorMax)) return;
		Move({ 0.f, 0.f, FloorGap - Ground.Dist });
	}

	static V3 Flat(V3 N) { N.Z = 0.f; return Unit(N); }
	V3 Along(V3 Delta, V3 Slope) const
	{
		return Slope.Z < 0.99999f && Slope.Z > 0.01f ? V3{ Delta.X, Delta.Y, -(Slope.X * Delta.X + Slope.Y * Delta.Y) / Slope.Z } : V3{ Delta.X, Delta.Y, 0.f };
	}

	/** Along the wall H, and out of the corner it makes with the next one (SlideAlongSurface, TwoWallAdjust). */
	void Slide(V3 Delta, Contact H, bool bGround)
	{
		V3 N = H.N;
		if (bGround && !(Walkable(H) && N.Z > 0.f)) N = Flat(N);
		V3 D = Delta - N * Dot(Delta, N);
		if (Dot(D, Delta) <= 0.f) return;
		const Contact H2 = Move(D);
		if (!H2.bHit()) return;
		if (!Walkable(H2)) Wall = H2;
		V3 N2 = H2.N;
		if (bGround && !(Walkable(H2) && N2.Z > 0.f)) N2 = Flat(N2);
		D = D * (1.f - H2.T);
		if (Dot(N, N2) <= 0.f) { const V3 X = Unit(Cross(N, N2)); D = X * Dot(D, X); }
		else D = D - N2 * Dot(D, N2);
		if (Dot(D, Delta) > 0.f) Move(D);
	}

	bool StepUp(V3 Delta, const Contact& H)
	{
		const float Feet = C.Z - B.Half - (Ground.Dist < FloorMax ? Ground.Dist : 0.f);
		if (H.P.Z > C.Z + B.Half - B.Radius || H.P.Z <= Feet) return false;
		const V3 Old = C;
		Move({ 0.f, 0.f, std::max(B.Step - (Ground.Dist < FloorMax ? Ground.Dist : 0.f), 0.f) });
		const Contact Fwd = Move({ Delta.X, Delta.Y, 0.f });
		if (Fwd.bHit())
		{
			if (Fwd.T <= 1e-4f && Dot(Delta, Fwd.N) * -1.f > 0.999f * Length(Delta)) { C = Old; return false; }
			Slide(V3{ Delta.X, Delta.Y, 0.f } * (1.f - Fwd.T), Fwd, true);
		}
		if (std::hypot(C.X - Old.X, C.Y - Old.Y) < 0.02f) { C = Old; return false; }
		const Contact Dn = Move({ 0.f, 0.f, -(B.Step + 2.f * FloorMax + B.Step) });
		if (Dn.bHit())
		{
			const bool bRim = std::hypot(Dn.P.X - C.X, Dn.P.Y - C.Y) > B.Radius - EdgeTolerance;
			if (Dn.P.Z - Feet > B.Step || !Walkable(Dn) || (bRim && Dn.P.Z > Feet + 0.5f)) { C = Old; return false; }
		}
		return true;
	}

	/** One move over the ground. False when it left it: the body is falling now. */
	bool Walk(V3 Delta)
	{
		Prepare({ Length(Delta) + 2.f, Length(Delta) + 2.f, 2.f * B.Step + 8.f });
		Free(5.f);
		Wall = {};
		const V3 Ramp = Ground.bWalkable ? Along(Delta, Ground.N) : Delta;
		Contact H = Move(Ramp);
		if (H.bHit())
		{
			float Left = 1.f - H.T;
			if (H.T > 0.f && H.N.Z > 1e-3f && Walkable(H))
			{
				H = Move(Along(Delta * Left, H.Surface));
				if (H.bHit()) Left *= 1.f - H.T;
			}
			if (H.bHit())
			{
				const V3 Rest = Delta * Left;
				if (!StepUp(Rest, H)) { Wall = H; Slide(Rest, H, true); }
			}
		}
		Settle();
		return Ground.bWalkable;
	}

	/** Falls (with a sideways and an upward speed) until it lands or lies still: false when there is no ground. */
	bool Fall(V3 V, const V3* Steer = nullptr)
	{
		const float Dt = 1.f / 60.f, From = C.Z;
		float Top = C.Z;
		int Still = 0;
		for (int Tick = 0; Tick < 3600; ++Tick)
		{
			const V3 Old = C;
			const float Vz = V.Z;
			V.Z = std::max(V.Z - B.Gravity * Dt, -4000.f);
			V3 Delta{ V.X * Dt, V.Y * Dt, 0.5f * (Vz + V.Z) * Dt };
			const float Side = std::hypot(Delta.X, Delta.Y) + 2.f;
			if (Delta.Z < -60.f || Side > 60.f) Prepare({ Side, Side, std::fabs(Delta.Z) + 2.f * B.Step });
			else Prepare({ Side, Side, 62.f + 2.f * B.Step });
			Free(5.f);
			Contact H = Move(Delta);
			if (H.bHit())
			{
				if (Landing(H)) { Settle(); Fallen = std::max(Fallen, Top - C.Z); return true; }
				Wall = H;
				V3 Rest = Delta * (1.f - H.T);
				V3 D = Rest - H.N * Dot(Rest, H.N);
				if (Dot(D, Rest) > 0.f || D.Z < 0.f)
				{
					// (HandleSlopeBoosting: a slope never lifts more than the move had)
					if (D.Z > 0.f && D.Z > Rest.Z) D.Z = std::max(0.f, Rest.Z);
					const Contact H2 = Move(D);
					if (H2.bHit())
					{
						if (Landing(H2)) { Settle(); Fallen = std::max(Fallen, Top - C.Z); return true; }
						const V3 X = Unit(Cross(H.N, H2.N));
						const V3 D2 = Dot(H.N, H2.N) <= 0.f ? X * Dot(D * (1.f - H2.T), X) : (D - H2.N * Dot(D, H2.N)) * (1.f - H2.T);
						if (D2.Z <= 0.f || Rest.Z > 0.f) Move(D2);
					}
				}
				V = { (C.X - Old.X) / Dt, (C.Y - Old.Y) / Dt, std::min((C.Z - Old.Z) / Dt, std::max(V.Z, 0.f)) };
			}
			if (Steer && std::hypot(V.X, V.Y) < B.Speed)
			{
				// (never into the wall: LimitAirControl)
				const V3 N = H.bHit() ? Flat(H.N) : V3{ 0.f, 0.f, 0.f };
				const V3 A = *Steer - N * std::min(0.f, Dot(*Steer, N));
				V = V + A * (B.Air * Dt);
			}
			Top = std::max(Top, C.Z);
			// wedged between two slopes counts as landed (PhysFalling: bDitch, or a second move of no length)
			Still = Length(C - Old) < 0.05f ? Still + 1 : 0;
			if (Still > 20) { Ground = FindFloor(); Ground.bWalkable = false; Fallen = std::max(Fallen, Top - C.Z); return true; }
			if (From - C.Z > Bottomless) break;
		}
		Fallen = std::max(Fallen, Top - C.Z);
		bVoid = true;
		return false;
	}

	bool Landing(const Contact& H) const
	{
		return Walkable(H) && H.P.Z < C.Z - B.Half + B.Radius && std::hypot(H.P.X - C.X, H.P.Y - C.Y) < B.Radius - EdgeTolerance;
	}
};

enum : int32_t { Arrived = 0, Blocked = 1, Fell = 2, Void = 3, NoRoom = 4 };

/** What Go() does when the ground ends. */
enum : uint32_t { StopAtFall = 1, JumpFirst = 2, JumpAtWalls = 4 };

/** Walks towards Goal (seen from above) until it is within Close of it, or gets no nearer. */
int32_t Go(Walker& W, V3 Goal, uint32_t How, float Close, float Most)
{
	float Nearest = FLT_MAX, Way = 0.f;
	int Idle = 0;
	Contact Stop;
	if (How & JumpFirst)
	{
		const V3 D = Walker::Flat(Goal - W.C);
		W.Prepare({ 2.f, 2.f, 2.f * W.B.Step });
		if (!W.Fall({ D.X * W.B.Speed, D.Y * W.B.Speed, W.B.Jump }, &D)) return Void;
		if (How & StopAtFall) return Fell;
	}
	while (Way < Most)
	{
		const V3 To{ Goal.X - W.C.X, Goal.Y - W.C.Y, 0.f };
		const float Dist = Length(To);
		if (Dist <= Close) return Arrived;
		if (Dist < Nearest - 0.5f) { Nearest = Dist; Idle = 0; }
		else if (++Idle > ((How & StopAtFall) ? 3 : 12))
		{
			W.Wall = Stop.bHit() ? Stop : W.Wall;
			if (!(How & JumpAtWalls)) return Blocked;
			const V3 D = To * (1.f / Dist);
			const V3 Old = W.C;
			if (!W.Fall({ D.X * 30.f, D.Y * 30.f, W.B.Jump }, &D)) return Void;
			const float Now = std::hypot(Goal.X - W.C.X, Goal.Y - W.C.Y);
			if (Now > Nearest - 5.f) return Blocked;
			Nearest = Now;
			Idle = 0;
			Way += Length(W.C - Old);
			continue;
		}
		const float L = std::min(Stride, Dist);
		const V3 D = To * (1.f / Dist);
		const V3 Old = W.C;
		const bool bOn = W.Walk(D * L);
		if (W.Wall.bHit()) Stop = W.Wall;
		if (!bOn)
		{
			const V3 V = (W.C - Old) * (W.B.Speed / Stride);
			const float Side = std::max(60.f, std::min(W.B.Speed, std::hypot(V.X, V.Y)));
			const float Z = W.C.Z;
			if (!W.Fall({ D.X * Side, D.Y * Side, 0.f }, &D)) return Void;
			// (over a rise the body leaves the ground for a frame: that is no fall)
			if ((How & StopAtFall) && Z - W.C.Z > W.B.Step) return Fell;
		}
		Way += L;
	}
	return Blocked;
}

/** Puts the body at its feet position P, or the free place next to it (Push sideways, Rise up), and on the floor. */
bool Place(Walker& W, V3 Feet, float Push, float Rise)
{
	const float Up[] = { FloorGap, 18.f, W.B.Step };
	for (float Lift : Up)
	{
		if (Lift > Rise + FloorGap) break;
		W.C = Feet + V3{ 0.f, 0.f, W.B.Half + Lift };
		W.Prepare({ Push + 2.f, Push + 2.f, 2.f * W.B.Step + 4.f });
		bool bFree = false;
		for (int Try = 0; Try < 10; ++Try)
		{
			const Contact H = Clearance(W.Near, W.C, W.B.Radius, W.B.Half, 1.f);
			if (!H.bHit() || H.T > -0.02f) { bFree = true; break; }
			const float Side = std::hypot(H.N.X, H.N.Y);
			if (Side < 0.35f) break;                       // from below or above: another height, not another place
			const float Go0 = (0.05f - H.T) / Side;
			W.C = W.C + Walker::Flat(H.N) * Go0;
			if (std::hypot(W.C.X - Feet.X, W.C.Y - Feet.Y) > Push) break;
		}
		if (!bFree) continue;
		W.Ground = W.FindFloor();
		if (!W.Ground.bWalkable) continue;
		W.Settle();
		return true;
	}
	return false;
}

// ---- the graph of standing places -------------------------------------------------------------------------------------

/** One place to stand. Link[d]: what a walk to the next cell (east, south, west, north) does. */
struct Spot
{
	float X, Y, Z;                         // feet, relative to the tile's corner
	uint8_t Link[4];                       // Way::
	uint8_t Layer[4];                      // the spot reached, counted from below in the next cell's column
	uint32_t Flags;                        // class of the floor (mask >> 5), then Spot bits
};
static_assert(sizeof(Spot) == 24);
enum Way : uint8_t { NoWay = 0, Walks = 1, Drops = 2, Falls = 3, Unseen = 4 };     // Unseen: stopped by what is not drawn
enum : uint32_t { SpotGhost = 1u << 16, /* and the next two: half a cell east, south */ DrawnBit = 1u, SolidBit = 2u, HullBit = 0x40000000u };

struct Drop { int32_t Spot, Dir; float X, Y, Z, Depth; int32_t State; };

struct Tile
{
	std::vector<Spot> Spots;
	std::vector<int32_t> Start;            // N * N + 1
	std::vector<Drop> Drops;
};

bool InsideHull(const Scene& S, const std::vector<Face>& Column, V3 P)
{
	// (the nearest hull face over the point: seen from behind, the point is in the hull)
	float Best = FLT_MAX;
	bool bIn = false;
	for (const Face& F : Column)
	{
		if (!(S.Items[F.Item].Mask & HullBit) || P.X < F.Lo.X || P.X > F.Hi.X || P.Y < F.Lo.Y || P.Y > F.Hi.Y || F.Hi.Z < P.Z) continue;
		std::vector<Face> One{ F };
		const Contact H = Plumb(One, P, FLT_MAX, 1.f);
		if (H.bHit() && H.T < Best) { Best = H.T; bIn = F.N.Z > 0.f; }
	}
	return bIn;
}

/** What a walk from P to each of the four next cells does. */
void Links(const Scene& S, const Scene& Seen, Walker& W, const Around& Home, const std::vector<std::vector<Spot>>& Columns, int M, int X, int Y,
	Spot& P, D3 Corner, float Cell, int32_t Number, std::vector<Drop>& Lost)
{
	const Body& B = W.B;
	const int Dx[4] = { 1, 0, -1, 0 }, Dy[4] = { 0, 1, 0, -1 };
	const auto Range = [&](int K) { return Cell * (float)(K - 1); };
	const V3 C{ P.X, P.Y, P.Z + B.Half };
	for (int D = 0; D < 4; ++D)
	{
		const auto& Next = Columns[(size_t)(Y + Dy[D]) * M + X + Dx[D]];
		int Aim = -1;
		for (int K = 0; K < (int)Next.size(); ++K) if (Aim < 0 || std::fabs(Next[K].Z - P.Z) < std::fabs(Next[Aim].Z - P.Z)) Aim = K;
		if (Aim >= 0 && std::fabs(Next[Aim].Z - P.Z) > 80.f) Aim = -1;
		const V3 Goal = Aim >= 0 ? V3{ Next[Aim].X, Next[Aim].Y, 0.f } : V3{ Range(X + Dx[D]) + 0.5f * Cell, Range(Y + Dy[D]) + 0.5f * Cell, 0.f };
		W.C = C;
		if (W.Air.Bounds.Lo.X != Home.Bounds.Lo.X || W.Air.Bounds.Lo.Z != Home.Bounds.Lo.Z) W.Air = Home;       // (a fall took it elsewhere)
		if (Aim >= 0 && std::fabs(Next[Aim].Z - P.Z) < 0.9f * Cell)
		{
			// nothing but floor between the two: no need to walk it
			const float R = B.Radius + 1.f, Zl = std::min(P.Z, Next[Aim].Z), Zh = std::max(P.Z, Next[Aim].Z);
			const V3 Lo{ std::min(P.X, Goal.X) - R, std::min(P.Y, Goal.Y) - R, Zl - 1.f }, Hi{ std::max(P.X, Goal.X) + R, std::max(P.Y, Goal.Y) + R, Zh + 2.f * B.Half + 1.f };
			bool bPlain = true;
			for (const Face& F : W.Air.Faces) if (std::fabs(F.N.Z) < B.CosWalk + 0.02f || F.Lo.Z > Zh + 40.f) if (!Around::Apart(F.Lo, F.Hi, Lo, Hi)) { bPlain = false; break; }
			if (bPlain) { P.Link[D] = Walks; P.Layer[D] = (uint8_t)Aim; continue; }
		}
		W.Air.Select(C - V3{ B.Radius + 1.f, B.Radius + 1.f, B.Half + B.Step + 4.f }, C + V3{ B.Radius + 1.f, B.Radius + 1.f, B.Half + B.Step }, W.Near);
		W.Ground = W.FindFloor();
		W.Fallen = 0.f;
		W.bVoid = false;
		W.Wall = {};
		int32_t State = Go(W, Goal, StopAtFall, 3.f, 8.f * Cell);
		if (State == Arrived && Aim < 0)
		{
			// (no place to stand, yet the body hangs on by its rim: what does one more step do?)
			const V3 Edge = W.C;
			State = Go(W, Goal + V3{ Dx[D] * Cell, Dy[D] * Cell, 0.f }, StopAtFall, 3.f, 8.f * Cell);
			if (State == Blocked) { State = Arrived; W.C = Edge; }
		}
		const float Feet = W.C.Z - B.Half;
		if (State == Arrived)
		{
			int K = -1;
			for (int I = 0; I < (int)Next.size(); ++I) if (std::fabs(Next[I].Z - Feet) < 15.f && (K < 0 || std::fabs(Next[I].Z - Feet) < std::fabs(Next[K].Z - Feet))) K = I;
			if (K >= 0) { P.Link[D] = Walks; P.Layer[D] = (uint8_t)K; continue; }
		}
		if (State == Blocked)
		{
			// (a near miss at the goal is still the way there)
			if (Aim >= 0 && std::hypot(W.C.X - Goal.X, W.C.Y - Goal.Y) < 12.f && std::fabs(Next[Aim].Z - Feet) < 15.f) { P.Link[D] = Walks; P.Layer[D] = (uint8_t)Aim; continue; }
			if (W.Wall.bHit())
			{
				const D3 At0{ Corner.X + W.Wall.P.X, Corner.Y + W.Wall.P.Y, Corner.Z + W.Wall.P.Z };
				::Near Q;
				Closest(Seen, At0, At0, 25.f, DrawnBit, Q);
				if (Q.Item < 0) P.Link[D] = Unseen;
			}
			continue;
		}
		P.Link[D] = State == Fell || State == Void ? Falls : Drops;
		Lost.push_back({ Number, D, W.C.X, W.C.Y, Feet, W.Fallen, State });
	}
}

void BuildTile(const Scene& S, const Scene& Seen, const Body& B, const uint8_t* SolidMat, D3 Corner, int N, float Cell, Tile& Out)
{
	constexpr int Block = 8;
	const int M = N + 2;                   // one more cell all round, for the links
	const float Push = 0.5f * Cell - 1.f;
	std::vector<std::vector<Spot>> Columns((size_t)M * M);
	Walker W(S, 2u, B);
	Around Deep, Drawn;
	W.Air.Origin = Deep.Origin = Drawn.Origin = Corner;
	std::vector<Face> Column;
	const float High = 1e6f;
	const auto Range = [&](int K) { return Cell * (float)(K - 1); };

	for (int By = 0; By < M; By += Block) for (int Bx = 0; Bx < M; Bx += Block)
	{
		const float Pad = B.Radius + Push + 8.f;
		const int Ex = std::min(M, Bx + Block), Ey = std::min(M, By + Block);
		Deep.Gather(S, 2u, nullptr, { Range(Bx) - Pad, Range(By) - Pad, -High }, { Range(Ex) + Pad, Range(Ey) + Pad, High });
		if (Deep.Faces.empty()) continue;
		std::vector<float> Heights;
		for (int Y = By; Y < Ey; ++Y) for (int X = Bx; X < Ex; ++X)
		{
			const float Px = Range(X) + 0.5f * Cell, Py = Range(Y) + 0.5f * Cell, R = B.Radius + Push + 2.f;
			Deep.Select({ Px - R, Py - R, -High }, { Px + R, Py + R, High }, Column);
			Heights.clear();
			for (const Face& F : Column)
			{
				if (std::fabs(F.N.Z) < 0.5f || Px < F.Lo.X || Px > F.Hi.X || Py < F.Lo.Y || Py > F.Hi.Y) continue;
				const std::vector<Face> One{ F };
				const Contact H = Plumb(One, { Px, Py, F.Hi.Z + 1.f }, FLT_MAX, -1.f);
				if (H.bHit()) Heights.push_back(H.P.Z);
			}
			std::sort(Heights.begin(), Heights.end());
			auto& Here = Columns[(size_t)Y * M + X];
			float Last = -FLT_MAX;
			for (size_t K = 0; K < Heights.size(); ++K)
			{
				const float Z = Heights[K];
				if (Z - Last < 4.f && K + 1 < Heights.size() && Heights[K + 1] - Z < 4.f) continue;
				Last = Z;
				W.Air.Faces.swap(Column);              // (the column stands in for the surroundings)
				W.Air.Bounds = { { -High, -High, -High }, { High, High, High } };
				const bool bStands = Place(W, { Px, Py, Z }, Push, B.Step);
				W.Air.Faces.swap(Column);
				if (!bStands) continue;
				const float Feet = W.C.Z - B.Half;
				if (Feet - Z > B.Step + 5.f || (!Here.empty() && Feet - Here.back().Z < 12.f)) continue;
				if (InsideHull(S, Column, W.C)) continue;
				Spot P{};
				P.X = W.C.X; P.Y = W.C.Y; P.Z = Feet;
				P.Flags = (S.Items[W.Ground.Item].Mask >> 5) & 0xffu;
				Here.push_back(P);
			}
			std::sort(Here.begin(), Here.end(), [](const Spot& A, const Spot& C2) { return A.Z < C2.Z; });
			if (Here.size() > 250) Here.resize(250);
		}
	}

	// the links, block by block and column by column: what is near is looked up in what is near the column
	std::vector<std::vector<Spot>> Done((size_t)N * N);
	std::vector<std::vector<Drop>> Gone((size_t)N * N);
	const float Span = B.Radius + 1.5f * Cell + 2.f;
	Around Home;
	Home.Origin = Corner;
	for (int By = 1; By <= N; By += Block) for (int Bx = 1; Bx <= N; Bx += Block)
	{
		const float Pad = Span + Push;
		const int Ex = std::min(N + 1, Bx + Block), Ey = std::min(N + 1, By + Block);
		Deep.Gather(S, 2u, nullptr, { Range(Bx) - Pad, Range(By) - Pad, -High }, { Range(Ex) + Pad, Range(Ey) + Pad, High });
		for (int Y = By; Y < Ey; ++Y) for (int X = Bx; X < Ex; ++X)
		{
			const auto& Here = Columns[(size_t)Y * M + X];
			if (Here.empty()) continue;
			auto& Kept = Done[(size_t)(Y - 1) * N + X - 1];
			auto& Lost = Gone[(size_t)(Y - 1) * N + X - 1];
			const V3 Middle{ Range(X) + 0.5f * Cell, Range(Y) + 0.5f * Cell, 0.f };
			Home.Bounds = { { Middle.X - Pad, Middle.Y - Pad, -High }, { Middle.X + Pad, Middle.Y + Pad, High } };
			Deep.Select(Home.Bounds.Lo, Home.Bounds.Hi, Home.Faces);
			W.Air.Bounds = {};
			for (Spot P : Here)
			{
				Links(S, Seen, W, Home, Columns, M, X, Y, P, Corner, Cell, (int32_t)Kept.size(), Lost);
				// something solid is drawn where the chest is: here, or half way to the next cells
				for (int K = 0; K < 3; ++K)
				{
					if (K && P.Link[K - 1] != Walks) continue;
					const V3 At0{ P.X + (K == 1 ? 0.5f * Cell : 0.f), P.Y + (K == 2 ? 0.5f * Cell : 0.f), P.Z + 100.f }, R{ Chest + 2.f, Chest + 2.f, 40.f };
					Drawn.Gather(Seen, SolidBit, SolidMat, At0 - R, At0 + R);
					if (Clearance(Drawn.Faces, At0, Chest, 40.f + Chest, 0.01f).bHit()) P.Flags |= SpotGhost << K;
				}
				Kept.push_back(P);
			}
		}
	}
	Out.Start.assign(1, 0);
	for (size_t K = 0; K < Done.size(); ++K)
	{
		for (Drop D : Gone[K]) { D.Spot += (int32_t)Out.Spots.size(); Out.Drops.push_back(D); }
		Out.Spots.insert(Out.Spots.end(), Done[K].begin(), Done[K].end());
		Out.Start.push_back((int32_t)Out.Spots.size());
	}
}
} // namespace

// ---- interface --------------------------------------------------------------------------------------------------------

EXPORT int32_t ww_spot_size() { return (int32_t)sizeof(Spot) * 1000 + (int32_t)sizeof(Drop); }

/** Walks N bodies from the feet positions From towards To. How: 1 stop after a fall, 2 begin with a running jump, 4 jump at
 *  walls. State: 0 arrived, 1 blocked, 2 fell, 3 into the void, 4 no room at the start. End: feet. Fallen: deepest fall.
 *  Stop (item, or -1) and StopAt: what blocked. */
EXPORT void ww_go(const void* Handle, int64_t N, const float* InBody, const double* From, const double* To, const uint32_t* How,
	uint32_t Mask, float Close, int32_t Threads, int32_t* State, double* End, float* Fallen, int32_t* Stop, double* StopAt)
{
	const Scene& S = *static_cast<const Scene*>(Handle);
	Parallel(N, 8, Threads, [&](int64_t A, int64_t E)
	{
		Body B;
		std::memcpy(&B, InBody, sizeof(B));
		Walker W(S, Mask, B);
		for (int64_t I = A; I < E; ++I)
		{
			W.Air.Origin = { From[3 * I], From[3 * I + 1], From[3 * I + 2] };
			W.Air.Bounds = {};
			W.Fallen = 0.f;
			W.bVoid = false;
			W.Wall = {};
			const V3 Goal{ (float)(To[3 * I] - From[3 * I]), (float)(To[3 * I + 1] - From[3 * I + 1]), 0.f };
			bool bIn = Place(W, {}, 8.f, B.Step);
			if (!bIn)
			{
				// wedged on ground too steep to stand on: free to slide, and to jump (ProcessLanded: every such halt is a landing)
				W.C = { 0.f, 0.f, B.Half + FloorGap };
				W.Prepare({ 12.f, 12.f, 2.f * B.Step + 4.f });
				W.Ground = {};
				bIn = W.Free(10.f);
				if (bIn && !(How[I] & JumpFirst))
				{
					const V3 D = Unit(Goal);
					bIn = W.Fall({ D.X * 60.f, D.Y * 60.f, 0.f }, &D);
				}
			}
			State[I] = W.bVoid ? Void : bIn ? Go(W, Goal, How[I], Close, 6.f * Length(Goal) + 200.f) : NoRoom;
			End[3 * I] = W.Air.Origin.X + W.C.X; End[3 * I + 1] = W.Air.Origin.Y + W.C.Y; End[3 * I + 2] = W.Air.Origin.Z + W.C.Z - B.Half;
			Fallen[I] = W.Fallen;
			Stop[I] = W.Wall.Item;
			StopAt[3 * I] = W.Air.Origin.X + W.Wall.P.X; StopAt[3 * I + 1] = W.Air.Origin.Y + W.Wall.P.Y; StopAt[3 * I + 2] = W.Air.Origin.Z + W.Wall.P.Z;
		}
	});
}

/** Drops N bodies at the feet positions P: Room: cm of free space round the capsule there (up to 50, negative: it is in
 *  something: Item), End: where it comes to stand, Fallen: how far down that is (-1: nothing to stand on). */
EXPORT void ww_drop(const void* Handle, int64_t N, const float* InBody, const double* P, uint32_t Mask, int32_t Threads, float* Room, int32_t* Item,
	double* End, float* Fallen, int32_t* FloorItem)
{
	const Scene& S = *static_cast<const Scene*>(Handle);
	Parallel(N, 8, Threads, [&](int64_t A, int64_t E)
	{
		Body B;
		std::memcpy(&B, InBody, sizeof(B));
		Walker W(S, Mask, B);
		for (int64_t I = A; I < E; ++I)
		{
			W.Air.Origin = { P[3 * I], P[3 * I + 1], P[3 * I + 2] };
			W.Air.Bounds = {};
			W.C = { 0.f, 0.f, B.Half };
			W.Prepare({ 50.f, 50.f, 50.f + B.Step });
			const Contact H = Clearance(W.Near, W.C, B.Radius, B.Half, 50.f);
			Room[I] = H.T;
			Item[I] = H.Item;
			W.Free(B.Radius);
			W.Fallen = 0.f;
			W.Ground = {};
			const bool bLands = W.Fall({ 0.f, 0.f, 0.f });
			Fallen[I] = bLands ? -(W.C.Z - B.Half) : -1.f;
			if (bLands && Fallen[I] < 0.f) Fallen[I] = 0.f;
			FloorItem[I] = W.Ground.bWalkable ? W.Ground.Item : -1;
			End[3 * I] = W.Air.Origin.X + W.C.X; End[3 * I + 1] = W.Air.Origin.Y + W.C.Y; End[3 * I + 2] = W.Air.Origin.Z + W.C.Z - B.Half;
		}
	});
}

/** Sweeps N upright capsules (Half == Radius: a sphere) from their centres A to B; Share of the way that is free. */
EXPORT void ww_sweep(const void* Handle, int64_t N, float Radius, float Half, const double* A, const double* B, uint32_t Mask, int32_t Threads,
	float* Share, int32_t* Item)
{
	const Scene& S = *static_cast<const Scene*>(Handle);
	Parallel(N, 32, Threads, [&](int64_t First, int64_t Last)
	{
		Around Air;
		for (int64_t I = First; I < Last; ++I)
		{
			Air.Origin = { A[3 * I], A[3 * I + 1], A[3 * I + 2] };
			const V3 D{ (float)(B[3 * I] - A[3 * I]), (float)(B[3 * I + 1] - A[3 * I + 1]), (float)(B[3 * I + 2] - A[3 * I + 2]) };
			const V3 R{ Radius + 1.f, Radius + 1.f, Half + 1.f };
			Box X;
			X.Add(V3{ 0.f, 0.f, 0.f });
			X.Add(D);
			Air.Gather(S, Mask, nullptr, X.Lo - R, X.Hi + R);
			const float L = Length(D);
			const Contact H = L > 0.f ? Sweep(Air.Faces, {}, Radius, Half, D * (1.f / L), L) : Contact{};
			Share[I] = H.bHit() ? H.T / L : 1.f;
			Item[I] = H.Item;
		}
	});
}

/** What firm thing stands within Radius of the rods A - B: its item and slot, or -1. */
EXPORT void ww_touch(const void* Handle, int64_t N, float Radius, const double* A, const double* B, uint32_t Mask, const uint8_t* SolidMat,
	int32_t Threads, int32_t* Item, int32_t* Slot)
{
	const Scene& S = *static_cast<const Scene*>(Handle);
	Parallel(N, 64, Threads, [&](int64_t First, int64_t Last)
	{
		Around Air;
		for (int64_t I = First; I < Last; ++I)
		{
			Air.Origin = { A[3 * I], A[3 * I + 1], A[3 * I + 2] };
			const V3 D{ (float)(B[3 * I] - A[3 * I]), (float)(B[3 * I + 1] - A[3 * I + 1]), (float)(B[3 * I + 2] - A[3 * I + 2]) };
			Box X;
			X.Add(V3{ 0.f, 0.f, 0.f });
			X.Add(D);
			const V3 R{ Radius, Radius, Radius };
			Air.Gather(S, Mask, SolidMat, X.Lo - R, X.Hi + R);
			float Best = Radius * Radius;
			Item[I] = Slot[I] = -1;
			for (const Face& F : Air.Faces)
			{
				V3 On, At0;
				const float Dd = SegmentTriangle({ 0.f, 0.f, 0.f }, D, F.A, F.B, F.C, On, At0);
				if (Dd < Best) { Best = Dd; Item[I] = F.Item; Slot[I] = F.Slot; }
			}
		}
	});
}

/** The standing places of square tiles of N x N cells. Corner: (tiles, 3), its z only an origin. Returns a handle to read. */
EXPORT void* ww_tiles(const void* Handle, const void* SeenHandle, const float* InBody, const uint8_t* SolidMat, int32_t Count, const double* Corner,
	int32_t N, float Cell, int32_t Threads)
{
	auto* Out = new std::vector<Tile>((size_t)Count);
	Body B;
	std::memcpy(&B, InBody, sizeof(B));
	Parallel(Count, 1, Threads, [&](int64_t First, int64_t Last)
	{
		for (int64_t I = First; I < Last; ++I)
			BuildTile(*static_cast<const Scene*>(Handle), *static_cast<const Scene*>(SeenHandle), B, SolidMat,
				{ Corner[3 * I], Corner[3 * I + 1], Corner[3 * I + 2] }, N, Cell, (*Out)[(size_t)I]);
	});
	return Out;
}
EXPORT void ww_tile_sizes(const void* Tiles, int32_t I, int32_t* Out)
{
	const Tile& T = (*static_cast<const std::vector<Tile>*>(Tiles))[(size_t)I];
	Out[0] = (int32_t)T.Spots.size();
	Out[1] = (int32_t)T.Drops.size();
}
EXPORT void ww_tile_read(const void* Tiles, int32_t I, void* Spots, void* Drops, int32_t* Start)
{
	const Tile& T = (*static_cast<const std::vector<Tile>*>(Tiles))[(size_t)I];
	std::memcpy(Spots, T.Spots.data(), sizeof(Spot) * T.Spots.size());
	std::memcpy(Drops, T.Drops.data(), sizeof(Drop) * T.Drops.size());
	std::memcpy(Start, T.Start.data(), 4 * T.Start.size());
}
EXPORT void ww_tiles_free(void* Tiles) { delete static_cast<std::vector<Tile>*>(Tiles); }

/** Marks in Seen everything the edges From -> To lead to from what is marked already. */
EXPORT void ww_flood(int32_t N, int64_t Edges, const int32_t* From, const int32_t* To, uint8_t* Seen)
{
	std::vector<int64_t> Start((size_t)N + 1, 0);
	for (int64_t E = 0; E < Edges; ++E) ++Start[(size_t)From[E] + 1];
	for (int32_t I = 0; I < N; ++I) Start[(size_t)I + 1] += Start[(size_t)I];
	std::vector<int32_t> Out((size_t)Edges), Todo;
	std::vector<int64_t> At0(Start.begin(), Start.end() - 1);
	for (int64_t E = 0; E < Edges; ++E) Out[(size_t)At0[(size_t)From[E]]++] = To[E];
	for (int32_t I = 0; I < N; ++I) if (Seen[I]) Todo.push_back(I);
	while (!Todo.empty())
	{
		const int32_t I = Todo.back();
		Todo.pop_back();
		for (int64_t E = Start[(size_t)I]; E < Start[(size_t)I + 1]; ++E) if (!Seen[Out[(size_t)E]]) { Seen[Out[(size_t)E]] = 1; Todo.push_back(Out[(size_t)E]); }
	}
}

/** Numbers the parts of the graph that hang together (edges taken both ways) among the marked spots; returns how many. */
EXPORT int32_t ww_parts(int32_t N, int64_t Edges, const int32_t* From, const int32_t* To, const uint8_t* In, int32_t* Part)
{
	std::vector<int32_t> Up((size_t)N);
	for (int32_t I = 0; I < N; ++I) Up[(size_t)I] = I;
	const auto Root = [&](int32_t I) { while (Up[(size_t)I] != I) { Up[(size_t)I] = Up[(size_t)Up[(size_t)I]]; I = Up[(size_t)I]; } return I; };
	for (int64_t E = 0; E < Edges; ++E) if (In[From[E]] && In[To[E]])
	{
		const int32_t A = Root(From[E]), B = Root(To[E]);
		if (A != B) Up[(size_t)std::max(A, B)] = std::min(A, B);
	}
	int32_t Count = 0;
	for (int32_t I = 0; I < N; ++I)
	{
		if (!In[I]) { Part[I] = -1; continue; }
		const int32_t R = Root(I);
		Part[I] = R == I ? Count++ : Part[R];
	}
	return Count;
}
