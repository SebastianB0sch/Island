// Duel Academy Island - the parts of human motion that no take can contain, because they depend on the moment:
// where the feet are planted while the body turns or stops, what the eyes rest on, when a character blinks, how a
// mouth moves through a sentence, how hard somebody breathes after a sprint.
//
// Plain state machines without engine objects: UDAAvatarAnimInstance and UDAAvatarComponent feed them and apply the
// result, and Tools/tests/test_living_motion.py compiles this file against Tools/tests/springs/ue_mock.h.

#pragma once

#include "CoreMinimal.h"

namespace DALiving
{
	/** Share of the remaining distance covered in Dt by an exponential approach at Rate (1/s), at any frame rate. */
	inline float Ease(float Rate, float Dt)
	{
		return 1.f - FMath::Exp(-Rate * Dt);
	}

	inline float Smooth01(float X)
	{
		const float T = FMath::Clamp(X, 0.f, 1.f);
		return T * T * (3.f - 2.f * T);
	}

	/** Signed difference B - A of two angles in degrees, in (-180, 180]. */
	inline double DeltaDeg(double A, double B)
	{
		double D = B - A;
		while (D > 180.0)
		{
			D -= 360.0;
		}
		while (D <= -180.0)
		{
			D += 360.0;
		}
		return D;
	}

	/** Critically damped spring: accelerates and settles without overshoot (SmoothTime ~ half the travel time). */
	inline void Damp(float& Value, float& Velocity, float Target, float SmoothTime, float Dt)
	{
		const float Omega = 2.f / FMath::Max(SmoothTime, 0.01f);
		const float X = Omega * Dt;
		const float K = 1.f / (1.f + X + 0.48f * X * X + 0.235f * X * X * X);
		const float Change = Value - Target;
		const float Temp = (Velocity + Omega * Change) * Dt;
		Velocity = (Velocity - Omega * Temp) * K;
		Value = Target + (Change + Temp) * K;
	}

	inline void DampTo(double& Value, double& Velocity, float SmoothTime, float Dt)
	{
		float V = static_cast<float>(Value);
		float S = static_cast<float>(Velocity);
		Damp(V, S, 0.f, SmoothTime, Dt);
		Value = V;
		Velocity = S;
	}

	// ------------------------------------------------------------------------------------------------- pace
	/** Share of the pace on level ground that is left on a slope. Grade: rise over run along the way, + uphill. A climb
	 *  costs speed from the first degree; downhill nobody slows until the slope is steep enough to brake on. */
	inline float SlopePace(float Grade)
	{
		return Grade >= 0.f ? 1.f / (1.f + 1.1f * Grade) : 1.f / (1.f + 0.9f * FMath::Max(0.f, -Grade - 0.2f));
	}

	/** Share of the pace left in water that stands Depth cm above the soles: none lost at the ankle, over half at the hips. */
	inline float WadePace(float Depth)
	{
		return FMath::Lerp(1.f, 0.42f, Smooth01((Depth - 12.f) / 83.f));
	}

	/** Forward lean of the back (degrees) that keeps the body over its feet on a slope; nothing while standing. */
	inline float SlopeLean(float Grade, float GroundSpeed)
	{
		const float Slope = FMath::RadiansToDegrees(FMath::Atan2(Grade, 1.f));
		return FMath::Clamp(Slope * (Slope > 0.f ? 0.42f : 0.2f), -6.f, 16.f) * FMath::Clamp(GroundSpeed / 150.f, 0.f, 1.f);
	}

	/** Rise over run of a floor with the unit normal N along the horizontal direction Way. */
	inline float GradeAlong(const FVector& N, const FVector& Way)
	{
		const double Long = FMath::Sqrt(Way.X * Way.X + Way.Y * Way.Y);
		return Long > 1e-3 && N.Z > 0.3 ? static_cast<float>(-(N.X * Way.X + N.Y * Way.Y) / (Long * N.Z)) : 0.f;
	}

	// ------------------------------------------------------------------------------------------------- feet
	/**
	 * Keeps the shoes where they touch the ground, in world space.
	 *   * moving: a foot in contact stays put while the body turns over it; the correction fades during its swing;
	 *   * standing: both feet stay planted while the body turns or a take changes the stance, until the stance has
	 *     become uncomfortable - then the feet are stepped to the new one, one after the other, the foot on the
	 *     inside of the turn first and landing where the turn is heading. Coming to a halt ends in a closing step.
	 * Works on the ball of each foot, so a take is free to raise a heel. [0] is the left foot.
	 */
	struct FFootPlant
	{
		struct FInput
		{
			FTransform ComponentToWorld = FTransform::Identity;
			/** Ball of each foot in the evaluated take, and the heading of the shoe (component space). */
			FVector Ball[2] = { FVector::ZeroVector, FVector::ZeroVector };
			FVector Toe[2] = { FVector(0.0, 1.0, 0.0), FVector(0.0, 1.0, 0.0) };
			bool bContact[2] = { true, true };
			/** Feet on the ground at all (not airborne, swimming, riding). */
			bool bGrounded = true;
			bool bStanding = true;
		};

		enum class EFoot : uint8 { Free, Planted, Stepping };

		struct FFoot
		{
			EFoot State = EFoot::Free;
			bool bTorn = false;                   // let go before the take lifts it: not planted again in this contact
			FVector At = FVector::ZeroVector;     // shown ball position (world, XY)
			double Yaw = 0.0;                     // shown heading (world, degrees)
			FVector Speed = FVector::ZeroVector;  // of the shown ball (world, cm/s)
			FVector From = FVector::ZeroVector;   // the step: where it began, how fast and how high the foot was
			FVector FromSpeed = FVector::ZeroVector;
			float FromLift = 0.f;
			double FromYaw = 0.0;
			float Time = 0.f;                     // 0 .. 1 through the step
			float Length = 0.3f;                  // seconds
			float Height = 0.f;                   // cm, peak of the step
			// result: what to add to the take
			FVector Shift = FVector::ZeroVector;  // world XY, cm
			double Turn = 0.0;                    // degrees about the world's up
			float Lift = 0.f;                     // cm
			float LiftSpeed = 0.f;
			// how fast the correction changes: a foot that leaves the ground sets off from rest, not at full swing
			FVector ShiftSpeed = FVector::ZeroVector;
			double TurnSpeed = 0.0;
		};

		static constexpr double StepDistance = 9.0;      // cm off the stance that asks for a step ...
		static constexpr double StepAngle = 24.0;        // ... or degrees
		static constexpr double SettleShare = 0.4;       // the second foot follows sooner, to close the stance
		static constexpr double MaxStandShift = 32.0;
		static constexpr double MaxStandTurn = 52.0;     // beyond this the planted shoe pivots on its ball
		static constexpr double MaxMoveShift = 12.0;
		static constexpr double MaxMoveTurn = 28.0;

		FFoot Foot[2];
		bool bReady = false;
		bool bWasGrounded = true;
		FVector LastOrigin = FVector::ZeroVector;
		FVector LastBall[2] = { FVector::ZeroVector, FVector::ZeroVector };
		double LastYaw = 0.0;
		float TurnRate = 0.f;                    // degrees / s, eased
		float SettleTimer = 0.f;

		void Reset()
		{
			bReady = false;
		}

		bool IsStepping() const
		{
			return Foot[0].State == EFoot::Stepping || Foot[1].State == EFoot::Stepping;
		}

		static double Heading(const FVector& V)
		{
			return FMath::RadiansToDegrees(FMath::Atan2(V.Y, V.X));
		}

		void Update(const FInput& In, float Dt)
		{
			const FVector Origin = In.ComponentToWorld.GetLocation();
			const double BodyYaw = Heading(In.ComponentToWorld.GetRotation().RotateVector(FVector(0.0, 1.0, 0.0)));
			const double Unit = FMath::Max(In.ComponentToWorld.GetScale3D().Z, 0.05);
			FVector Ball[2];
			double Yaw[2];
			for (int32 i = 0; i < 2; ++i)
			{
				Ball[i] = In.ComponentToWorld.TransformPosition(In.Ball[i]);
				Ball[i].Z = 0.0;
				Yaw[i] = Heading(In.ComponentToWorld.GetRotation().RotateVector(In.Toe[i]));
			}
			if (!bReady || (Origin - LastOrigin).SizeSquared() > 150.0 * 150.0)
			{
				// first frame or a teleport: start from the take
				bReady = true;
				TurnRate = 0.f;
				SettleTimer = 0.f;
				for (int32 i = 0; i < 2; ++i)
				{
					Foot[i] = FFoot();
					Foot[i].At = Ball[i];
					Foot[i].Yaw = Yaw[i];
					Foot[i].State = In.bGrounded && In.bContact[i] ? EFoot::Planted : EFoot::Free;
					LastBall[i] = Ball[i];
				}
				LastOrigin = Origin;
				LastYaw = BodyYaw;
				return;
			}
			if (Dt <= 0.f)
			{
				return;
			}
			const float Rate = static_cast<float>(DeltaDeg(LastYaw, BodyYaw)) / Dt;
			const double BodySpeed = (Origin - LastOrigin).Size() / Dt;
			TurnRate += (FMath::Clamp(Rate, -540.f, 540.f) - TurnRate) * Ease(18.f, Dt);
			LastYaw = BodyYaw;
			LastOrigin = Origin;
			SettleTimer = FMath::Max(0.f, SettleTimer - Dt);

			for (int32 i = 0; i < 2; ++i)
			{
				FFoot& F = Foot[i];
				// a low foot that still travels with the swing is not down yet (or no longer)
				const double Speed = (Ball[i] - LastBall[i]).Size() / Dt;
				const bool bDown = In.bContact[i] && Speed < (F.State == EFoot::Planted ? 0.75 : 0.5) * BodySpeed + 50.0 * Unit;
				LastBall[i] = Ball[i];
				if (!In.bGrounded)
				{
					F.State = EFoot::Free;
				}
				else if (In.bStanding)
				{
					if (F.State == EFoot::Free)
					{
						if (In.bContact[i] || !bWasGrounded)      // (both feet take a landing)
						{
							F.State = EFoot::Planted;
						}
						else
						{
							// caught in mid-swing: it carries on into the stance
							BeginStep(F, 0.3f, static_cast<float>(Unit) * 2.5f);
							const FVector Way = (Ball[i] - F.At).GetSafeNormal();
							const double Along = FVector::DotProduct(F.FromSpeed, Way);
							F.FromSpeed = Along > 0.0 ? Way * Along : F.FromSpeed * 0.2;   // no detour
						}
					}
				}
				else if (F.State == EFoot::Stepping || !bDown)
				{
					// (a turn sweeps the take's foot away while it is still on the floor)
					F.bTorn = F.bTorn || (F.State == EFoot::Planted && In.bContact[i]);
					F.State = EFoot::Free;
				}
				else if (F.State == EFoot::Free && !F.bTorn)
				{
					F.State = EFoot::Planted;
				}
				F.bTorn = F.bTorn && In.bContact[i] && !In.bStanding;
			}
			bWasGrounded = In.bGrounded;
			if (In.bGrounded && In.bStanding && !IsStepping())
			{
				double Need[2];
				for (int32 i = 0; i < 2; ++i)
				{
					const double D = (Foot[i].At - Ball[i]).Size() / (StepDistance * Unit);
					const double A = DeltaDeg(Foot[i].Yaw, Yaw[i]) / StepAngle;
					Need[i] = FMath::Sqrt(D * D + A * A);
				}
				// the foot on the inside of the turn opens the stance first (turning left: the left foot)
				if (FMath::Abs(TurnRate) > 5.f)
				{
					Need[TurnRate > 0.f ? 0 : 1] *= 1.2;
				}
				const int32 Pick = Need[0] >= Need[1] ? 0 : 1;
				if (Need[Pick] > (SettleTimer > 0.f ? SettleShare : 1.0))
				{
					const float Hurry = FMath::Clamp(FMath::Abs(TurnRate) / 180.f, 0.f, 1.f);
					const float Reach = FMath::Clamp(static_cast<float>(Need[Pick]) * 0.5f, 0.f, 1.f);
					BeginStep(Foot[Pick], FMath::Lerp(0.36f, 0.24f, Hurry),
						static_cast<float>(Unit) * FMath::Lerp(2.5f, 7.f, Reach));
				}
			}
			for (int32 i = 0; i < 2; ++i)
			{
				FFoot& F = Foot[i];
				const FVector Was = F.At;
				if (F.State == EFoot::Planted)
				{
					Damp(F.Lift, F.LiftSpeed, 0.f, 0.035f, Dt);
				}
				if (F.State == EFoot::Stepping)
				{
					F.Time = FMath::Min(1.f, F.Time + Dt / F.Length);
					// land where the stance will be when the foot comes down
					const double Ahead = static_cast<double>(TurnRate) * F.Length * (1.f - F.Time);
					const FQuat Turn(FVector(0.0, 0.0, 1.0), FMath::DegreesToRadians(Ahead));
					FVector To = Origin + Turn.RotateVector(Ball[i] - Origin);
					To.Z = 0.0;
					const float P = Smooth01(F.Time);
					const float U = F.Time;
					F.At = F.From + (To - F.From) * static_cast<double>(P)
						+ F.FromSpeed * static_cast<double>(F.Length * U * (1.f - U) * (1.f - U));
					F.Yaw = F.FromYaw + DeltaDeg(F.FromYaw, Yaw[i] + Ahead) * P;
					// off the ground and back onto it without a jerk, highest a little before half way
					const float Up = FMath::Sin(3.14159265f * FMath::Pow(F.Time, 0.85f));
					const float Arc = F.Height * Up * Up + F.FromLift * (1.f - P);
					// a swing caught by the halt sinks faster than the step rises: no scuffing over the floor
					Damp(F.Lift, F.LiftSpeed, FMath::Max(Arc, Clearance((F.At - Was).Size() / Dt, In.Ball[i].Z, Unit)), 0.02f, Dt);
					if (F.Time >= 1.f)
					{
						F.State = EFoot::Planted;
						SettleTimer = 0.7f;
					}
				}
				else if (F.State == EFoot::Free)
				{
					FVector Rest = F.Shift;
					DampTo(Rest.X, F.ShiftSpeed.X, 0.1f, Dt);
					DampTo(Rest.Y, F.ShiftSpeed.Y, 0.1f, Dt);
					double RestTurn = F.Turn;
					DampTo(RestTurn, F.TurnSpeed, 0.1f, Dt);
					const FVector To = Ball[i] + Rest;
					float Want = 0.f;
					if (In.bGrounded)
					{
						Want = Clearance((To - F.At).Size() / Dt, In.Ball[i].Z, Unit);
					}
					Damp(F.Lift, F.LiftSpeed, Want, F.bTorn ? 0.012f : 0.028f, Dt);
					F.At = To;
					F.Yaw = Yaw[i] + RestTurn;
				}
				// braking to a halt, the body still rolls on over the last planted shoe: the slower, the further it may trail
				const double Slow = FMath::Clamp(1.0 - BodySpeed / (240.0 * Unit), 0.0, 1.0);
				const double MaxShift = (In.bStanding ? MaxStandShift : FMath::Lerp(MaxMoveShift, MaxStandShift, Slow)) * Unit;
				const double MaxTurn = In.bStanding ? MaxStandTurn : MaxMoveTurn;
				FVector Shift = F.At - Ball[i];
				double Turn = DeltaDeg(Yaw[i], F.Yaw);
				if (F.State == EFoot::Planted)
				{
					const double Size = Shift.Size();
					// a limit the shown foot already exceeds (a stop in mid-turn) is eased back, never snapped
					const double Allowed = FMath::Max(MaxShift, F.Shift.Size() - 60.0 * Unit * Dt);
					// Turning about at a run, the body leaves the shoe behind faster than any stride: it comes off the floor
					// from where it stands and is set down anew, instead of being dragged along at the end of the leg.
					F.bTorn = !In.bStanding && BodySpeed > 240.0 * Unit && Size > MaxShift;
					if (Size > Allowed && !F.bTorn)
					{
						Shift = Shift * (Allowed / Size);
					}
					const double AllowedTurn = FMath::Max(MaxTurn, FMath::Abs(F.Turn) - 200.0 * Dt);
					Turn = FMath::Clamp(Turn, -AllowedTurn, AllowedTurn);
				}
				if (F.State != EFoot::Free)
				{
					F.ShiftSpeed = (Shift - F.Shift) / Dt;
					F.TurnSpeed = FMath::Clamp(DeltaDeg(F.Turn, Turn) / Dt, -400.0, 400.0);
					const double Fast = F.ShiftSpeed.Size();
					const double Limit = FMath::Max(500.0 * Unit, 1.6 * BodySpeed);
					if (Fast > Limit)
					{
						F.ShiftSpeed = F.ShiftSpeed * (Limit / Fast);
					}
				}
				if (F.State == EFoot::Planted && F.bTorn)
				{
					F.State = EFoot::Free;
				}
				F.At = Ball[i] + Shift;
				F.Speed = (F.At - Was) / Dt;
				F.Yaw = Yaw[i] + Turn;
				F.Shift = Shift;
				F.Turn = Turn;
			}
		}

	private:
		/** A shoe that travels is off the ground: a slow walk (part idle) hardly lifts it by itself. cm to add. */
		static float Clearance(double Speed, double Height, double Unit)
		{
			const float Travel = static_cast<float>(Speed / Unit);
			const float Clear = 2.4f * Smooth01((Travel - 15.f) / 90.f) - static_cast<float>(Height);
			return static_cast<float>(Unit) * FMath::Clamp(Clear, 0.f, 2.4f);
		}

		static void BeginStep(FFoot& F, float Length, float Height)
		{
			F.State = EFoot::Stepping;
			F.From = F.At;
			F.FromLift = F.Lift;
			F.FromSpeed = F.Speed * FMath::Min(1.0, 250.0 / FMath::Max(F.Speed.Size(), 1.0));
			F.FromYaw = F.Yaw;
			F.Time = 0.f;
			F.Length = Length;
			F.Height = Height;
		}
	};

	/** The capsule climbs a stair or kerb in one frame; the body it carries rises over a step instead. */
	struct FStairEase
	{
		float Offset = 0.f;           // cm added to the avatar's height
		float Speed = 0.f;            // cm/s: a flight of stairs becomes one steady climb
		float Climb = 0.f;            // cm/s: how fast the last few steps went up or down
		double LastZ = 0.0;
		bool bHave = false;

		/** FloorTan: steepness of the ground under the capsule (rise over run). Without it a stair can only be told from a
		 *  slope by being steeper than any walkable one, and a runner covers so much ground in a frame that none is. */
		float Update(double Z, float GroundSpeed, bool bGrounded, float Dt, float FloorTan = 1.f)
		{
			float Risen = 0.f;
			if (bHave && bGrounded && Dt > 0.f)
			{
				const float Step = static_cast<float>(Z - LastZ);
				// what the slope underfoot accounts for is no stair (nor is anything a walkable slope of 45 degrees could)
				const float Slope = GroundSpeed * Dt * (FMath::Clamp(FloorTan, 0.f, 1.f) + 0.05f) + 1.f;
				if (FMath::Abs(Step) > Slope && FMath::Abs(Step) < 55.f)
				{
					Offset = FMath::Clamp(Offset - Step, -45.f, 45.f);
					Risen = Step;
				}
			}
			LastZ = Z;
			bHave = bGrounded;
			if (Dt > 0.f)
			{
				// The easing trails a steady climb by its time times the climb: a hand's breadth at a walk, a runner would
				// go up a flight waist-deep in it. So it aims ahead by most of that while the steps keep coming.
				Climb = bGrounded ? Climb + (Risen / Dt - Climb) * (1.f - FMath::Exp(-Dt / 0.12f)) : 0.f;
				const float Time = bGrounded ? FMath::Lerp(0.14f, 0.07f, FMath::Clamp(GroundSpeed / 620.f, 0.f, 1.f)) : 0.07f;
				Damp(Offset, Speed, 0.6f * Time * Climb, Time, Dt);
			}
			if (FMath::Abs(Offset) < 0.02f && FMath::Abs(Speed) < 1.f && FMath::Abs(Climb) < 1.f)
			{
				Offset = 0.f;
				Speed = 0.f;
				Climb = 0.f;
			}
			return Offset;
		}
	};

	// ------------------------------------------------------------------------------------------------- eyes
	/** Lids: down fast, a moment shut, up slower. Every few seconds, sometimes twice, and with large gaze shifts. */
	struct FBlink
	{
		float Timer = 2.f;
		float Clock = -1.f;
		bool bDouble = false;

		static float Lid(float T)
		{
			if (T <= 0.f || T >= 0.29f)
			{
				return 0.f;
			}
			return T < 0.08f ? Smooth01(T / 0.08f) : (T < 0.12f ? 1.f : 1.f - Smooth01((T - 0.12f) / 0.17f));
		}

		void Trigger()
		{
			if (Clock < 0.f)
			{
				Clock = 0.f;
				bDouble = false;
			}
		}

		float Update(float Dt, bool bTalking, FRandomStream& Rng)
		{
			Timer -= Dt;
			if (Timer <= 0.f && Clock < 0.f)
			{
				Clock = 0.f;
				bDouble = Rng.FRand() < 0.15f;
			}
			if (Clock < 0.f)
			{
				return 0.f;
			}
			Clock += Dt;
			const float Lids = FMath::Max(Lid(Clock), bDouble ? Lid(Clock - 0.33f) : 0.f);
			if (Clock > (bDouble ? 0.63f : 0.3f))
			{
				Clock = -1.f;
				// people blink about twice as often in conversation
				Timer = bTalking ? Rng.FRandRange(1.2f, 3.6f) : Rng.FRandRange(2.f, 6.5f);
			}
			return Lids;
		}
	};

	/**
	 * Where a character looks. The eyes jump (saccades) and rest; the head follows a tenth of a second later and
	 * more slowly, the eyes turning back in their sockets as it arrives. Somebody looked at is looked at from
	 * feature to feature, with a glance away every few seconds - more often while speaking. With nothing to look
	 * at the eyes still wander. Angles in degrees relative to the body: +yaw to the character's left, +pitch up.
	 */
	struct FGaze
	{
		static constexpr float MaxYaw = 75.f;
		static constexpr float MaxPitch = 32.f;

		// results
		float HeadYaw = 0.f;
		float HeadPitch = 0.f;
		/** 0 = the head is the take's, 1 = it points along HeadYaw / HeadPitch. */
		float HeadWeight = 0.f;
		/** Gaze direction; relative to the body with HeadWeight, relative to the head without. */
		float EyeYaw = 0.f;
		float EyePitch = 0.f;
		bool bBlink = false;

		float YawVel = 0.f, PitchVel = 0.f, WeightVel = 0.f;
		float LagYaw = 0.f, LagPitch = 0.f;
		float WantYaw = 0.f, WantPitch = 0.f;
		float FixTimer = 0.f, FixYaw = 0.f, FixPitch = 0.f;
		float AvertTimer = 3.f, AvertLeft = 0.f, AvertYaw = 0.f, AvertPitch = 0.f;
		float React = 0.f;
		bool bHad = false;

		void Update(float Dt, bool bTarget, float TargetYaw, float TargetPitch, bool bTalking, FRandomStream& Rng)
		{
			bBlink = false;
			// what stands behind is let go of rather than stared at over the shoulder
			const bool bSee = bTarget && FMath::Abs(TargetYaw) < (bHad ? 125.f : 105.f);
			FixTimer -= Dt;
			if (FixTimer <= 0.f)
			{
				if (bSee)
				{
					FixTimer = Rng.FRandRange(0.45f, 1.7f);
					FixYaw = Rng.FRandRange(-1.8f, 1.8f);
					FixPitch = Rng.FRandRange(-2.f, 1.2f);
				}
				else
				{
					FixTimer = Rng.FRandRange(0.6f, 3.f);
					const float Far = Rng.FRand() < 0.25f ? 1.f : 0.45f;
					FixYaw = Rng.FRandRange(-22.f, 22.f) * Far;
					FixPitch = Rng.FRandRange(-9.f, 5.f) * Far;
				}
			}
			if (bSee)
			{
				if (AvertLeft > 0.f)
				{
					AvertLeft -= Dt;
					if (AvertLeft <= 0.f)
					{
						AvertYaw = AvertPitch = 0.f;
						AvertTimer = bTalking ? Rng.FRandRange(1.8f, 4.5f) : Rng.FRandRange(4.f, 9.f);
					}
				}
				else
				{
					AvertTimer -= Dt;
					if (AvertTimer <= 0.f)
					{
						AvertLeft = Rng.FRandRange(0.5f, 1.3f);
						AvertYaw = Rng.FRandRange(12.f, 24.f) * (Rng.FRand() < 0.5f ? -1.f : 1.f);
						AvertPitch = Rng.FRandRange(-9.f, bTalking ? 7.f : 2.f);
					}
				}
			}
			else
			{
				AvertLeft = AvertYaw = AvertPitch = 0.f;
				AvertTimer = FMath::Max(AvertTimer, 1.5f);
			}
			const float BaseYaw = bSee ? FMath::Clamp(TargetYaw, -MaxYaw, MaxYaw) : 0.f;
			const float BasePitch = bSee ? FMath::Clamp(TargetPitch, -MaxPitch, MaxPitch) : 0.f;
			const float NewYaw = BaseYaw + AvertYaw + FixYaw;
			const float NewPitch = BasePitch + AvertPitch + FixPitch;
			if (bSee != bHad)
			{
				React = 0.12f;
				if (bSee && HeadWeight < 0.05f)
				{
					HeadYaw = HeadPitch = YawVel = PitchVel = 0.f;
					LagYaw = LagPitch = 0.f;
				}
			}
			bBlink = FMath::Abs(NewYaw - WantYaw) > 14.f && Rng.FRand() < 0.7f;
			WantYaw = NewYaw;
			WantPitch = NewPitch;
			bHad = bSee;

			// eyes: a saccade is over in 30 - 80 ms
			const float Jump = Ease(42.f, Dt);
			EyeYaw += (WantYaw - EyeYaw) * Jump;
			EyePitch += (WantPitch - EyePitch) * Jump;

			// head: after the reaction time, most of the way, and hardly at all for a glance aside
			React = FMath::Max(0.f, React - Dt);
			if (React <= 0.f && bSee)
			{
				LagYaw = BaseYaw * 0.88f + AvertYaw * 0.3f;
				LagPitch = BasePitch * 0.8f + AvertPitch * 0.3f;
			}
			Damp(HeadYaw, YawVel, LagYaw, 0.34f, Dt);
			Damp(HeadPitch, PitchVel, LagPitch, 0.34f, Dt);
			Damp(HeadWeight, WeightVel, bSee && React <= 0.f ? 1.f : 0.f, bSee ? 0.25f : 0.5f, Dt);
			HeadWeight = FMath::Clamp(HeadWeight, 0.f, 1.f);
		}
	};

	// ------------------------------------------------------------------------------------------------- voice
	/** Mouth shapes (A I U E O) of made-up speech: phrases of syllables with their stresses, and breaths between. */
	struct FSpeech
	{
		float Weight[5] = { 0.f, 0.f, 0.f, 0.f, 0.f };
		float PhraseLeft = 0.f;
		float PauseLeft = 0.f;
		float Clock = 0.f;
		float Length = 0.16f;
		float Stress = 0.8f;
		int32 Vowel = 0;
		bool bWas = false;

		void Next(FRandomStream& Rng)
		{
			// how often each vowel comes up in Japanese speech: a 24, i 21, u 23, e 11, o 21 %
			const float R = Rng.FRand();
			Vowel = R < 0.24f ? 0 : (R < 0.45f ? 1 : (R < 0.68f ? 2 : (R < 0.79f ? 3 : 4)));
			Clock = 0.f;
			Length = Rng.FRandRange(0.115f, 0.2f);
			Stress = Rng.FRandRange(0.5f, 1.f);
			if (PhraseLeft < 0.35f)
			{
				Length *= 1.35f;      // the last syllable is drawn out and falls
				Stress *= 0.8f;
			}
		}

		void Update(float Dt, bool bTalking, FRandomStream& Rng)
		{
			if (bTalking && !bWas)
			{
				PauseLeft = Rng.FRandRange(0.05f, 0.2f);
				PhraseLeft = 0.f;
			}
			bWas = bTalking;
			float Open = 0.f;
			if (bTalking)
			{
				if (PauseLeft > 0.f)
				{
					PauseLeft -= Dt;
					if (PauseLeft <= 0.f)
					{
						PhraseLeft = Rng.FRandRange(0.8f, 2.6f);
						Next(Rng);
					}
				}
				else
				{
					Clock += Dt;
					PhraseLeft -= Dt;
					// a syllable opens on its vowel and nearly closes for the consonant of the next one
					const float T = FMath::Clamp(Clock / Length, 0.f, 1.f);
					Open = Stress * (T < 0.4f ? Smooth01(T / 0.4f) : 1.f - 0.85f * Smooth01((T - 0.4f) / 0.6f));
					if (Clock >= Length)
					{
						if (PhraseLeft <= 0.f)
						{
							PauseLeft = Rng.FRandRange(0.18f, 0.65f);
						}
						else
						{
							Next(Rng);
						}
					}
				}
			}
			static const float Widest[5] = { 0.8f, 0.55f, 0.55f, 0.6f, 0.7f };
			for (int32 i = 0; i < 5; ++i)
			{
				const float Target = i == Vowel ? Open * Widest[i] : 0.f;
				Weight[i] += (Target - Weight[i]) * Ease(26.f, Dt);
			}
		}
	};

	// ------------------------------------------------------------------------------------------------ breath
	/** Running makes a character breathe harder; it takes a while to calm down again. */
	struct FExertion
	{
		/** Share of the run's speed that is still easy when there is a sprint above it: a jog at its own pace leaves the
		 *  breath a little deeper, only sprinting takes it away. */
		static constexpr float JogShare = 0.65f;

		float Level = 0.f;            // 0 rested .. 1 out of breath
		float Phase = 0.f;

		/** Extra chest expansion, 0 .. Level, on top of the quiet breathing of the takes. */
		float Update(float Dt, float Speed, float EasySpeed, float HardSpeed)
		{
			const float Work = Smooth01((Speed - EasySpeed * 1.2f) / FMath::Max(1.f, HardSpeed - EasySpeed * 1.2f));
			Level += (Work - Level) * Ease(Work > Level ? 1.f / 9.f : 1.f / 14.f, Dt);
			Phase += Dt * FMath::Lerp(0.3f, 0.72f, Level);
			while (Phase >= 1.f)
			{
				Phase -= 1.f;
			}
			// in over 40 % of the breath, out over the rest
			const float In = Phase < 0.4f ? Smooth01(Phase / 0.4f) : 1.f - Smooth01((Phase - 0.4f) / 0.6f);
			return In * Smooth01(Level * 1.4f);
		}
	};
}
