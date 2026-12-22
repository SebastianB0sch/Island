// The rider's posture through a ride: pulling away, boosting, braking to a stop, a jump and its landing. The code
// under test is copied verbatim out of DAMotorcycleComponent (see style.py).
#include "ue_mock.h"
#include "DALivingMotion.h"
#include "style_extract.inc"
#include <cmath>
#include <cstdio>
#include <algorithm>

static int Bad = 0;
static void Check(bool Ok, const char* What, double Value) { printf("  %s %-66s %.3f\n", Ok ? "ok  " : "FAIL", What, Value); Bad += !Ok; }

int main()
{
  for (double Fps : {30.0, 60.0, 120.0})
  {
    UDAMotorcycleComponent B; B.FootDownAlpha = 1.f; B.bFootDownWanted = true;
    const float Dt = float(1 / Fps); double Speed = 0, Jolt = 0, Lo = 0, Hi = 0, Last[4] = {0, 0, 1, 0}, Rate[4] = {};
    double StopFoot = 0, RideFoot = 1, Tuck = 0, Air = 0, End = 1, Braced = 0;
    for (int k = 0; k < int(24 * Fps); ++k)
    {
      const double t = k / Fps, Was = Speed;
      const bool Braking = t > 9 && t < 12.5, Jump = t > 16 && t < 16.9;
      const double Want = t < 1 || Braking || t > 21 ? 0 : t > 4 && t < 9 ? 2100 : 900;
      Speed += std::clamp(Want - Speed, -900.0 / Fps, 700.0 / Fps);
      FDABikePose P; P.ForwardSpeed = float(Speed); P.Throttle = Want > Speed - 1 && Want > 0 ? 0.8f : 0.f; P.bAirborne = Jump; P.bBoosting = t > 4 && t < 9;
      B.UpdateRiderStyle(Dt, P, float((Speed - Was) * Fps), Braking);
      B.bWasAirborne = Jump;                       // as UpdatePose does at the end of its frame
      const double Now[4] = {B.StandAlpha, B.TuckAlpha, B.FootDownAlpha, B.DriveAlpha};
      for (int i = 0; i < 4; ++i)
      {
        const double R = (Now[i] - Last[i]) * Fps; Jolt = std::max(Jolt, std::fabs(R - Rate[i])); Rate[i] = R; Last[i] = Now[i];
        if (i < 3) { Lo = std::min(Lo, Now[i]); Hi = std::max(Hi, Now[i]); }
      }
      if (t > 3 && t < 3.1) RideFoot = Now[2]; if (t > 8.9 && t < 9) Tuck = Now[1]; if (t > 11 && t < 11.1) Braced = Now[3];
      if (t > 12.4 && t < 12.5) StopFoot = Now[2]; if (Jump) Air = std::max(Air, Now[0]); End = Now[0];
    }
    printf("rider at %g fps\n", Fps);
    Check(RideFoot < 0.02, "the foot is on the peg while riding", RideFoot);
    Check(Tuck > 0.9, "chest down when boosting", Tuck);
    Check(Braced < -0.7, "braced on the brakes", Braced);
    Check(StopFoot > 0.9, "the foot is on the ground at a stop", StopFoot);
    Check(Air > 0.9, "up on the pegs over a jump", Air);
    Check(End < 0.02, "and seated again", End);
    Check(Lo > -0.01 && Hi < 1.01, "no overshoot", std::max(-Lo, Hi - 1));
    Check(Jolt < 150 / Fps, "the posture gathers speed gently (1/s per frame)", Jolt);
  }
  printf(Bad ? "STYLE FAIL\n" : "STYLE OK\n");
  return Bad != 0;
}
