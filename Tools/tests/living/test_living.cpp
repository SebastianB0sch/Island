// Runs DALivingMotion.h and the body IK of DAAvatarAnimInstance.cpp (extracted verbatim by extract.py) against
// ../springs/ue_mock.h: a cast-sized skeleton stands, turns on the spot, comes to a halt, walks a curve, stands on a
// slope and on a stair, looks at somebody, talks, blinks and gets out of breath - at 30, 60 and 120 frames a second.
// Driven by Tools/tests/test_living_motion.py.
#include "CoreMinimal.h"
#include "DALivingMotion.h"
#include <cstdio>
#include <set>
#include "body_extract.inc"

namespace
{
int Failures = 0;
void Check(bool Ok, const char* What, double Value = 0.0)
{
  if (!Ok) ++Failures;
  printf("  %s %-66s %.3f\n", Ok ? "ok  " : "FAIL", What, Value);
}

struct Skel
{
  FReferenceSkeleton Ref;
  std::vector<FTransform> RestCS;
  int Add(const std::string& Name, int Parent, FVector Pos, const FQuat& Rot)
  {
    FTransform C(Rot, Pos), L = C;
    if (Parent >= 0)
    {
      const FTransform& P = RestCS[Parent];
      L.R = (P.R.Inverse() * C.R).GetNormalized();
      L.T = P.R.Inverse().RotateVector(C.T - P.T);
    }
    Ref.Names.push_back(Name); Ref.Parents.push_back(Parent); Ref.Ref.Add(L); RestCS.push_back(C);
    return (int)Ref.Names.size() - 1;
  }
  int Find(const char* N) const { return Ref.FindBoneIndex(N); }
};

std::mt19937 Rng(11);
FQuat RandomRot()
{
  std::uniform_real_distribution<double> U(-1.0, 1.0);
  return FQuat(FVector(U(Rng), U(Rng), U(Rng)).GetSafeNormal(), U(Rng) * 3.0);
}

Skel MakeCast()          // every bone with an arbitrary rest rotation: the solvers may not depend on bone axes
{
  Skel S;
  const int Root = S.Add("root", -1, {0, 0, 0}, FQuat::Identity);
  const int Pelvis = S.Add("pelvis", Root, {0, 0, 93}, RandomRot());
  const int S1 = S.Add("spine_01", Pelvis, {0, 0, 101}, RandomRot());
  const int S2 = S.Add("spine_02", S1, {0, 0, 112}, RandomRot());
  const int S3 = S.Add("spine_03", S2, {0, 0, 123.5}, RandomRot());
  const int Neck = S.Add("neck_01", S3, {0, 0, 139.5}, RandomRot());
  const int Head = S.Add("head", Neck, {0, 0, 147.5}, RandomRot());
  S.Add("J_Adj_L_FaceEye", Head, {2, 4, 153}, RandomRot());
  S.Add("J_Adj_R_FaceEye", Head, {-2, 4, 153}, RandomRot());
  for (int Side = 0; Side < 2; ++Side)
  {
    const double X = Side == 0 ? 1.0 : -1.0;
    const std::string Sx = Side == 0 ? "_l" : "_r";
    const int Clav = S.Add("clavicle" + Sx, S3, {X * 3.0, 0, 140}, RandomRot());
    const int Up = S.Add("upperarm" + Sx, Clav, {X * 17.5, 0, 139}, RandomRot());
    const int Lo = S.Add("lowerarm" + Sx, Up, {X * 44.0, 0, 139}, RandomRot());
    S.Add("hand" + Sx, Lo, {X * 67.5, 0, 139}, RandomRot());
    const int Th = S.Add("thigh" + Sx, Pelvis, {X * 8.8, 0, 87.5}, RandomRot());
    const int Ca = S.Add("calf" + Sx, Th, {X * 8.8, 0.6, 47}, RandomRot());
    const int Fo = S.Add("foot" + Sx, Ca, {X * 8.8, 0, 8.5}, RandomRot());
    S.Add("ball" + Sx, Fo, {X * 8.8, 10.5, 3}, RandomRot());
  }
  return S;
}

const Skel S = MakeCast();
DARiderIK::FRig Rig;
typedef FCSPose<FCompactPose> FPose;

/** A take: the pelvis at Hips, the ball of each foot at Sole, the head nodded by Nod degrees. */
FPose Take(const FVector& Hips, const FVector (&Sole)[2], double Nod = 0.0)
{
  FPose CS;
  CS.Parent = S.Ref.Parents;
  for (auto& L : S.Ref.Ref) CS.Pose.L.push_back(L);
  CS.Pose.L[S.Find("pelvis")].T = Hips;
  FTransform Pelvis = CS.Pose.L[S.Find("pelvis")];
  for (int i = 0; i < 2; ++i)
  {
    const auto& Leg = Rig.Leg[i];
    const FVector Hip = (CS.Pose.L[Leg.Bone[0]] * Pelvis).T;
    FVector Knee, End, Hinge;
    DARiderIK::SolveTwoBone(Hip, Sole[i] + Rig.AnkleFromBall[i], FVector(0, 1, 0), Leg.Length[0], Leg.Length[1], Knee, End, Hinge);
    const FQuat Q[3] = {
      DARiderIK::AlignFrame(Leg.RestDir[0], Leg.RestHinge, (Knee - Hip).GetSafeNormal(), Hinge) * Leg.RestRot[0],
      DARiderIK::AlignFrame(Leg.RestDir[1], Leg.RestHinge, (End - Knee).GetSafeNormal(), Hinge) * Leg.RestRot[1], Leg.RestRot[2] };
    FQuat Parent = Pelvis.R;
    for (int k = 0; k < 3; ++k)
    {
      CS.Pose.L[Leg.Bone[k]].R = (Parent.Inverse() * Q[k]).GetNormalized();
      Parent = Q[k];
    }
  }
  const int H = S.Find("head"), N = S.Find("neck_01");
  CS.Pose.L[H].R = (S.RestCS[N].R.Inverse() * FQuat(FVector(1, 0, 0), Nod / 57.2958) * S.RestCS[H].R).GetNormalized();
  return CS;
}

FVector At(FPose& CS, const char* N) { return CS.GetComponentSpaceTransform(FCompactPoseBoneIndex(S.Find(N))).T; }
FQuat Turned(FPose& CS, const char* N)
{
  return (CS.GetComponentSpaceTransform(FCompactPoseBoneIndex(S.Find(N))).R * S.RestCS[S.Find(N)].R.Inverse()).GetNormalized();
}
FVector SoleOf(FPose& CS, int Side)
{
  const char* N = Side == 0 ? "foot_l" : "foot_r";
  return At(CS, N) - Turned(CS, N).RotateVector(Rig.AnkleFromBall[Side]);
}
const FVector Stance[2] = { FVector(11, 8, 0), FVector(-11, 5, 0) };
const FVector Hips(0, 0, 90.5);
FTransform World(double YawDeg, FVector P = {}, double Scale = 1.0)
{
  FTransform T(FQuat(FVector(0, 0, 1), YawDeg / 57.2958), P);
  T.S = FVector(Scale, Scale, Scale);
  return T;
}

bool SameLengths(FPose& CS)
{
  static const char* Bones[] = { "thigh_l", "calf_l", "foot_l", "thigh_r", "calf_r", "foot_r", "spine_03", "head" };
  for (const char* N : Bones)
  {
    const int B = S.Find(N), P = S.Ref.Parents[B];
    const double Got = (At(CS, N) - CS.GetComponentSpaceTransform(FCompactPoseBoneIndex(P)).T).Size();
    if (std::fabs(Got - S.Ref.Ref[B].T.Size()) > 0.02 || !std::isfinite(Got)) return false;
  }
  return true;
}

void Standing()
{
  printf("standing on flat ground\n");
  DABodyIK::FFeetState St;
  DABodyIK::FFeet In;
  In.bGrounded = true;
  double Worst = 0;
  for (int f = 0; f < 60; ++f)
  {
    FPose A = Take(Hips, Stance), B = Take(Hips, Stance);
    DABodyIK::ApplyFeet(Rig, A, World(20, {100, 50, 7}), In, 1.f / 60.f, St);
    for (const char* N : { "pelvis", "calf_l", "calf_r", "foot_l", "ball_r" }) Worst = std::max(Worst, (At(A, N) - At(B, N)).Size());
  }
  Check(Worst < 1e-3, "the take is left alone (cm)", Worst);
}

void TurnOnTheSpot(double Fps, double Scale)
{
  printf("turning 110 degrees on the spot at %.0f fps, scale %.2f\n", Fps, Scale);
  DABodyIK::FFeetState St;
  DABodyIK::FFeet In;
  In.bGrounded = true;
  double Yaw = 0, Slide = 0, Jump = 0, Late = 0, Twist = 0;
  int Steps = 0, Air = 0, First = -1;
  bool Lengths = true;
  FVector Last[2];
  DALiving::FFootPlant::EFoot Was[2] = { DALiving::FFootPlant::EFoot::Planted, DALiving::FFootPlant::EFoot::Planted };
  const int Frames = (int)(2.4 * Fps);
  for (int f = 0; f < Frames; ++f)
  {
    if (f > 0.2 * Fps) Yaw = std::min(110.0, Yaw + 150.0 / Fps);
    const FTransform W = World(Yaw, {}, Scale);
    FPose A = Take(Hips, Stance);
    DABodyIK::ApplyFeet(Rig, A, W, In, (float)(1.0 / Fps), St);
    Lengths &= SameLengths(A);
    int Up = 0;
    for (int i = 0; i < 2; ++i)
    {
      const FVector P = W.TransformPosition(SoleOf(A, i));
      const auto& F = St.Plant.Foot[i];
      if (f > 0)
      {
        const double D = FVector(P.X - Last[i].X, P.Y - Last[i].Y, 0).Size();
        if (F.State == DALiving::FFootPlant::EFoot::Planted && Was[i] == F.State) Slide = std::max(Slide, D);
        Jump = std::max(Jump, D * Fps);
      }
      if (F.State == DALiving::FFootPlant::EFoot::Stepping)
      {
        ++Up;
        if (Was[i] != F.State) { ++Steps; if (First < 0) First = i; }
      }
      Was[i] = F.State;
      Last[i] = P;
      Twist = std::max(Twist, std::fabs(F.Turn));
      if (f == Frames - 1) Late = std::max(Late, (P - W.TransformPosition(Stance[i])).Size());
    }
    Air = std::max(Air, Up);
  }
  Check(Lengths, "no bone is stretched");
  Check(Slide < 0.02, "a planted shoe does not slide (cm per frame)", Slide);
  Check(Air == 1, "one foot at a time is in the air", Air);
  Check(Steps >= 3 && Steps <= 8, "steps", Steps);
  Check(First == 0, "turning left, the left foot goes first", First);
  Check(Twist <= 56.0, "shoes never twist further from the body than (degrees)", Twist);
  Check(Late < 5.0, "ends in the stance of the take (cm)", Late);
  Check(Jump < 420.0, "fastest foot (cm/s)", Jump);
}

void WalkAndStop(double Fps)
{
  printf("walking a curve and stopping in mid-stride at %.0f fps\n", Fps);
  DABodyIK::FFeetState St;
  DABodyIK::FFeet In;
  In.bGrounded = true;
  double Yaw = 0, Slide = 0, Off = 0, Jump = 0;
  FVector P;
  FVector Last[2];
  bool WasDown[2] = { false, false };
  const double Stop = 3.3;
  for (int f = 0; f < (int)(5.0 * Fps); ++f)
  {
    const double T = f / Fps;
    const bool Moving = T < Stop;
    FVector Sole[2];
    for (int i = 0; i < 2; ++i)
    {
      const double Ph = std::fmod(std::min(T, Stop) + 0.5 * i, 1.0);
      const double X = i == 0 ? 7.0 : -7.0;
      Sole[i] = Ph < 0.6 ? FVector(X, 45 - 150 * Ph, 0) : FVector(X, -45 + 90 * (Ph - 0.6) / 0.4, 12 * std::sin(M_PI * (Ph - 0.6) / 0.4));
      if (!Moving) Sole[i] = FMath::Lerp(Sole[i], Stance[i], 1.0 - std::exp(-(T - Stop) * 14.0));
    }
    if (Moving)
    {
      Yaw += 40.0 / Fps;
      P += FQuat(FVector(0, 0, 1), Yaw / 57.2958).RotateVector(FVector(0, 150.0 / Fps, 0));
    }
    In.bStanding = !Moving;
    In.Moving = Moving ? 1.f : 0.f;
    const FTransform W = World(Yaw, P);
    FPose A = Take(FVector(0, 0, 86.0), Sole);
    DABodyIK::ApplyFeet(Rig, A, W, In, (float)(1.0 / Fps), St);
    for (int i = 0; i < 2; ++i)
    {
      const FVector Q = W.TransformPosition(SoleOf(A, i));
      const bool Down = St.Plant.Foot[i].State == DALiving::FFootPlant::EFoot::Planted;
      const double D = FVector(Q.X - Last[i].X, Q.Y - Last[i].Y, 0).Size();
      if (f > Fps && Down && WasDown[i]) Slide = std::max(Slide, D * Fps);
      if (f > Fps) Jump = std::max(Jump, D * Fps);
      Last[i] = Q; WasDown[i] = Down;
      if (T > 4.9) Off = std::max(Off, FVector(Q.X, Q.Y, 0).Size() < 1e9 ? (Q - W.TransformPosition(Stance[i])).Size() : 0);
    }
  }
  Check(Slide < 12.0, "planted shoes slide at most (cm/s; 40 deg/s over 0.6 s of stance)", Slide);
  Check(Jump < 700.0, "fastest foot (cm/s)", Jump);
  Check(Off < 5.0, "closing steps end in the stance (cm)", Off);
}

void Ground()
{
  printf("slope and stair\n");
  for (int Case = 0; Case < 2; ++Case)
  {
    DABodyIK::FFeetState St;
    DABodyIK::FFeet In;
    In.bGrounded = true;
    const double Tan = std::tan(15.0 / 57.2958);
    for (int i = 0; i < 2; ++i)
    {
      In.Ground[i] = Case == 0 ? (float)(Tan * (Stance[i].Y + (i == 0 ? 14 : -20))) : (i == 0 ? 17.f : 0.f);
      if (Case == 0) In.Normal[i] = FVector(0, -Tan, 1).GetSafeNormal();
    }
    FVector Feet[2] = { FVector(11, Stance[0].Y + 14, 0), FVector(-11, Stance[1].Y - 20, 0) };
    double Err = 0, Knee = 1e9, Tilt = 0;
    bool Lengths = true;
    for (int f = 0; f < 90; ++f)
    {
      FPose A = Take(FVector(0, 0, 86), Feet);
      DABodyIK::ApplyFeet(Rig, A, World(0), In, 1.f / 60.f, St);
      if (f < 80) continue;
      Lengths &= SameLengths(A);
      for (int i = 0; i < 2; ++i)
      {
        Err = std::max(Err, std::fabs(SoleOf(A, i).Z - In.Ground[i]));
        const FVector H = At(A, i ? "thigh_r" : "thigh_l"), K = At(A, i ? "calf_r" : "calf_l"), F = At(A, i ? "foot_r" : "foot_l");
        Knee = std::min(Knee, (K - (H + F) * 0.5).Y);
        Tilt = std::max(Tilt, std::acos(std::min(1.0, FVector::DotProduct(Turned(A, i ? "foot_r" : "foot_l").RotateVector(FVector(0, 0, 1)), In.Normal[i]))) * 57.2958);
      }
    }
    printf(" %s\n", Case == 0 ? "15 degree slope" : "left foot on a 17 cm stair");
    Check(Lengths, "no bone is stretched");
    Check(Err < 0.3, "soles on the ground (cm)", Err);
    Check(Tilt < 1.0, "shoes flat on it (degrees)", Tilt);
    Check(Knee > 0.0, "knees point forward (cm)", Knee);
  }
}

void Looking(double Fps)
{
  printf("looking at somebody 50 degrees to the left at %.0f fps\n", Fps);
  DALiving::FGaze G;
  FRandomStream R(5);
  DABodyIK::FUpperState St;
  const int Eye[2] = { S.Find("J_Adj_L_FaceEye"), S.Find("J_Adj_R_FaceEye") };
  double Mean = 0, Fast = 0, LastYaw = 0, NodLo = 1e9, NodHi = -1e9, EyeFirst = 0, EyeMax = 0, Back = 1;
  int N = 0, Blinks = 0;
  for (int f = 0; f < (int)(24 * Fps); ++f)
  {
    const double T = f / Fps;
    const bool Look = T > 2 && T < 20;
    G.Update((float)(1 / Fps), Look, 50.f, 6.f, false, R);
    Blinks += G.bBlink;
    FPose A = Take(Hips, Stance, 6.0 * std::sin(2 * M_PI * T * 1.5));
    DABodyIK::FUpper U;
    U.HeadYaw = G.HeadYaw; U.HeadPitch = G.HeadPitch; U.HeadWeight = G.HeadWeight; U.EyeYaw = G.EyeYaw; U.EyePitch = G.EyePitch;
    DABodyIK::ApplyUpper(Rig, A, S.RestCS[S.Find("head")].R, Eye, U, (float)(1 / Fps), St, false);
    float Yaw, Pitch, EyeYaw, EyePitch;
    DABodyIK::Angles(Turned(A, "head").RotateVector(FVector(0, 1, 0)), Yaw, Pitch);
    DABodyIK::Angles((Turned(A, "head").Inverse() * Turned(A, "J_Adj_L_FaceEye")).RotateVector(FVector(0, 1, 0)), EyeYaw, EyePitch);
    if (f > 0) Fast = std::max(Fast, std::fabs(Yaw - LastYaw) * Fps);
    LastYaw = Yaw;
    EyeMax = std::max(EyeMax, (double)std::fabs(EyeYaw));
    if (T > 2 && T < 2.12) EyeFirst = std::max(EyeFirst, EyeYaw - 0.2 * Yaw);
    if (T > 6 && T < 20) { Mean += Yaw; ++N; NodLo = std::min(NodLo, (double)Pitch); NodHi = std::max(NodHi, (double)Pitch); }
    if (T > 23.5) Back = Yaw;
  }
  Mean /= N;
  Check(Mean > 38 && Mean < 50, "the head turns most of the way (degrees)", Mean);
  Check(EyeFirst > 8, "the eyes are there before the head (degrees)", EyeFirst);
  Check(EyeMax <= 12.1, "eyes stay in their sockets (degrees)", EyeMax);
  Check(Fast < 320, "fastest head turn (degrees/s)", Fast);
  Check(NodHi - NodLo > 9, "a nod survives the look (degrees)", NodHi - NodLo);
  Check(std::fabs(Back) < 1.5, "and the head comes back afterwards (degrees)", Back);
  Check(Blinks >= 1, "blinks with a gaze shift", Blinks);
}

void Riding()
{
  printf("eyes of a motorcycle rider\n");
  const int Eye[2] = { S.Find("J_Adj_L_FaceEye"), S.Find("J_Adj_R_FaceEye") };
  FDARiderIKTargets T;
  T.Pelvis = FVector(0, 3.8, 108.5);
  for (int i = 0; i < 2; ++i) { const double X = i ? -1 : 1; T.Grip[i] = FVector(32.3 * X, 47, 118.3); T.Ball[i] = FVector(16.2 * X, 19, 39.4); }
  FPose A = Take(Hips, Stance), B = Take(Hips, Stance);
  DARiderIK::Apply(Rig, A, T, 1.f);
  DARiderIK::Apply(Rig, B, T, 1.f);
  DABodyIK::FUpper U;
  U.HeadYaw = 40; U.HeadWeight = 0.6f; U.EyeYaw = 20; U.Breath = 1.f;
  DABodyIK::FUpperState St;
  DABodyIK::ApplyUpper(Rig, A, S.RestCS[S.Find("head")].R, Eye, U, 1 / 60.f, St, true);
  Check((At(A, "head") - At(B, "head")).Size() < 1e-6 && (At(A, "hand_l") - At(B, "hand_l")).Size() < 1e-6, "head and hands stay as the rider IK posed them");
  Check((At(A, "J_Adj_L_FaceEye") - At(B, "J_Adj_L_FaceEye")).Size() < 0.01, "the eyes stay in the head (cm)", (At(A, "J_Adj_L_FaceEye") - At(B, "J_Adj_L_FaceEye")).Size());
  float Yaw, Pitch;
  DABodyIK::Angles((Turned(A, "head").Inverse() * Turned(A, "J_Adj_L_FaceEye")).RotateVector(FVector(0, 1, 0)), Yaw, Pitch);
  Check(std::fabs(Yaw - 8.4) < 0.1, "and turn in it (degrees)", Yaw);
}

void Face(double Fps)
{
  printf("talking for a minute at %.0f fps\n", Fps);
  DALiving::FSpeech Sp;
  DALiving::FBlink B;
  FRandomStream R(3);
  const float Dt = (float)(1 / Fps);
  int Closed = 0, Open = 0, Blinks = 0, Syllables = 0, N = (int)(60 * Fps);
  float Was = 0, WasOpen = 0, Rate = 0;
  bool Rising = false;
  std::set<int> Vowels;
  for (int f = 0; f < N; ++f)
  {
    Sp.Update(Dt, true, R);
    const float L = B.Update(Dt, true, R);
    if (L > 0.5f && Was <= 0.5f) ++Blinks;
    Was = L;
    float Sum = 0;
    for (int i = 0; i < 5; ++i) { Sum += Sp.Weight[i]; if (Sp.Weight[i] > 0.2f) Vowels.insert(i); }
    Rate = std::max(Rate, std::fabs(Sum - WasOpen));
    if (Rising && Sum < WasOpen - 1e-4f && Sum > 0.12f) { ++Syllables; Rising = false; }
    if (Sum > WasOpen + 1e-4f) Rising = true;
    WasOpen = Sum;
    if (Sum < 0.05f) ++Closed;
    if (Sum > 0.3f) ++Open;
  }
  Check(Vowels.size() == 5, "all vowels", Vowels.size());
  Check(Syllables > 170 && Syllables < 420, "syllables a minute", Syllables);
  Check(Closed > 0.08 * N && Closed < 0.4 * N, "share of pauses", (double)Closed / N);
  Check(Open > 0.2 * N, "share with an open mouth", (double)Open / N);
  Check(Blinks >= 12 && Blinks <= 40, "blinks a minute", Blinks);
  for (int f = 0; f < Fps; ++f) Sp.Update(Dt, false, R);
  float Rest = 0;
  for (float W : Sp.Weight) Rest += W;
  Check(Rest < 0.01f, "the mouth closes afterwards", Rest);
}

void Breath()
{
  printf("breath and stairs\n");
  DALiving::FExertion E;
  float Peak = 0;
  for (int f = 0; f < 60 * 60; ++f) Peak = std::max(Peak, E.Update(1 / 60.f, 150.f, 150.f, 420.f));
  Check(Peak < 0.01f, "a walk is no exertion", Peak);
  for (int f = 0; f < 15 * 60; ++f) E.Update(1 / 60.f, 420.f, 150.f, 420.f);
  Check(E.Level > 0.7f, "15 s of running is", E.Level);
  Peak = 0;
  for (int f = 0; f < 4 * 60; ++f) Peak = std::max(Peak, E.Update(1 / 60.f, 0.f, 150.f, 420.f));
  Check(Peak > 0.7f, "still heaving after the stop", Peak);
  for (int f = 0; f < 45 * 60; ++f) E.Update(1 / 60.f, 0.f, 150.f, 420.f);
  Check(E.Level < 0.1f, "calm again within a minute", E.Level);
  // with a sprint to go to, the run take (420 cm/s) is a jog: a minute of it shows, but nobody pants
  DALiving::FExertion Jog, Dash;
  const float Easy = 420.f * DALiving::FExertion::JogShare;
  for (int f = 0; f < 60 * 60; ++f) Jog.Update(1 / 60.f, 400.f, Easy, 650.f);
  for (int f = 0; f < 15 * 60; ++f) Dash.Update(1 / 60.f, 620.f, Easy, 650.f);
  Check(Jog.Level > 0.05f && Jog.Level < 0.45f, "a minute of jogging", Jog.Level);
  Check(Dash.Level > 0.7f && Dash.Level > 2 * Jog.Level, "15 s of sprinting", Dash.Level);

  DALiving::FStairEase Ease;
  double Z = 0, Shown = 0, Jump = 0;
  for (int f = 0; f < 120; ++f)
  {
    if (f == 30 || f == 50) Z += 17.0;
    const double Now = Z + Ease.Update(Z, 200.f, true, 1 / 60.f);
    if (f > 0) Jump = std::max(Jump, std::fabs(Now - Shown));
    Shown = Now;
  }
  Check(Jump < 4.0, "17 cm stairs lift the body by at most (cm per frame)", Jump);
  Check(std::fabs(Shown - Z) < 0.1, "and it arrives", Shown - Z);
  double Off = 0;
  for (int f = 0; f < 120; ++f) { Z += 200.0 / 60 * 0.6; Off = std::max(Off, (double)std::fabs(Ease.Update(Z, 200.f, true, 1 / 60.f))); }
  Check(Off < 0.1, "a slope is no stair (cm)", Off);

  // a flight of 16 x 32 cm stairs at the player's jog and sprint: the capsule goes up a riser every few frames, on treads
  // that are level (FloorTan 0); the body follows the flight, neither jerking nor staying behind in it
  for (const float V : { 400.f, 620.f })
  {
    for (const int Fps : { 30, 60, 120 })
    {
      const float Dt = 1.f / Fps;
      DALiving::FStairEase Run;
      double Was = 0, Rate = 0, Snap = 0, Behind = 0, Ahead = 0, Last = 0;
      for (int f = 0; f < 3 * Fps; ++f)
      {
        const double X = V * Dt * f;
        const double Tread = X < 200 ? 0 : std::min(20.0, std::floor((X - 200) / 32) + 1) * 16, Line = X < 184 ? 0 : std::min(320.0, (X - 184) * 0.5);
        const double Now = Tread + Run.Update(Tread, V, true, Dt, 0.f);
        if (f > 1) Snap = std::max(Snap, std::fabs((Now - Was) / Dt - Rate));
        Rate = f ? (Now - Was) / Dt : 0;
        Was = Now;
        Behind = std::max(Behind, Line - Now);
        Ahead = std::max(Ahead, Now - Line);
        Last = Now - Tread;
      }
      printf("  %g cm/s at %d fps:\n", V, Fps);
      Check(Snap < 200, "a flight changes the body's rise within a frame by at most (cm/s)", Snap);
      Check(Behind < 18, "the body stays below the flight by at most (cm)", Behind);
      Check(Ahead < 9, "and overshoots it by at most (cm)", Ahead);
      Check(std::fabs(Last) < 0.1, "and it arrives", Last);
      // the same climb as a hill: the floor's own tangent says so, at any speed
      DALiving::FStairEase Hill;
      double H = 0, Worst = 0;
      for (int f = 0; f < 2 * Fps; ++f) { H += V * Dt * 0.5; Worst = std::max(Worst, (double)std::fabs(Hill.Update(H, V, true, Dt, 0.5f))); }
      Check(Worst < 0.1, "a hill of the same steepness is no stair (cm)", Worst);
    }
  }
}

void Hills()
{
  printf("hills and water\n");
  Check(DALiving::SlopePace(0.f) == 1.f && DALiving::WadePace(0.f) == 1.f && DALiving::WadePace(10.f) == 1.f, "level ground and wet soles cost nothing");
  bool Falls = true;
  for (float G = 0.f; G < 1.f; G += 0.05f) Falls &= DALiving::SlopePace(G + 0.05f) < DALiving::SlopePace(G) && DALiving::SlopePace(-G - 0.05f) <= DALiving::SlopePace(-G);
  Check(Falls, "steeper is slower, up and down");
  Check(DALiving::SlopePace(0.36f) > 0.65f && DALiving::SlopePace(0.36f) < 0.8f, "pace left on a hill of 20 degrees", DALiving::SlopePace(0.36f));
  Check(620.f * DALiving::SlopePace(1.f) > 250.f, "a sprint up the steepest walkable slope (cm/s)", 620.f * DALiving::SlopePace(1.f));
  Check(DALiving::SlopePace(0.3f) < DALiving::SlopePace(-0.3f), "up is harder than down");
  Check(DALiving::WadePace(95.f) < 0.45f && DALiving::WadePace(300.f) > 0.4f, "pace left in water to the hips", DALiving::WadePace(95.f));
  const double A = 20 / 57.2958;
  const FVector N(0, -std::sin(A), std::cos(A));
  Check(std::fabs(DALiving::GradeAlong(N, FVector(0, 300, 40)) - std::tan(A)) < 1e-4, "grade straight up the hill", DALiving::GradeAlong(N, FVector(0, 300, 40)));
  Check(std::fabs(DALiving::GradeAlong(N, FVector(200, 0, 0))) < 1e-4 && DALiving::GradeAlong(N, FVector(0, -5, 0)) < 0 && DALiving::GradeAlong(N, FVector(0, 0, 0)) == 0.f, "none across it, negative down it, none without a way");
  Check(DALiving::SlopeLean(0.8f, 0.f) == 0.f && DALiving::SlopeLean(0.8f, 400.f) <= 16.f && DALiving::SlopeLean(-0.8f, 400.f) >= -6.f, "nobody leans while standing, nor without limit");

  const int Eye[2] = { S.Find("J_Adj_L_FaceEye"), S.Find("J_Adj_R_FaceEye") };
  for (int WithFeet = 0; WithFeet < 2; ++WithFeet)
  {
    FPose P0 = Take(Hips, Stance), P1 = Take(Hips, Stance);
    for (FPose* P : { &P0, &P1 })
    {
      if (WithFeet)
      {
        DABodyIK::FFeet In; In.bGrounded = true; In.Ground[0] = 9.f; In.Ground[1] = -4.f;
        DABodyIK::FFeetState St;
        for (int f = 0; f < 60; ++f) { *P = Take(Hips, Stance); DABodyIK::ApplyFeet(Rig, *P, World(0), In, 1 / 60.f, St); }
      }
      DABodyIK::FUpper U; U.Lean = P == &P1 ? 12.f : 0.f;
      DABodyIK::FUpperState Up;
      DABodyIK::ApplyUpper(Rig, *P, S.RestCS[S.Find("head")].R, Eye, U, 1 / 60.f, Up, false);
    }
    auto Tip = [&](const char* Bone, double& Out) {
      const FVector V = (Turned(P1, Bone) * Turned(P0, Bone).Inverse()).RotateVector(FVector(0, 0, 1));
      Out = std::atan2(V.Y, V.Z) * 57.2958;
    };
    double Chest, Head;
    Tip("spine_03", Chest); Tip("head", Head);
    printf(WithFeet ? "  on uneven ground:\n" : "  on a floor:\n");
    Check(std::fabs(Chest - 12) < 0.1, "the chest leans forward (degrees)", Chest);
    Check(Head > 0.5 && Head < 2, "the head stays up (degrees)", Head);
    Check((At(P1, "head") - At(P0, "head")).Y > 5, "and comes forward (cm)", (At(P1, "head") - At(P0, "head")).Y);
    Check((SoleOf(P1, 0) - SoleOf(P0, 0)).Size() + (SoleOf(P1, 1) - SoleOf(P0, 1)).Size() < 1e-6, "over feet that have not moved");
    Check(SameLengths(P1), "no bone is stretched");
  }
}
}

int main()
{
  DARiderIK::Build(Rig, S.Ref, [](int32 I) { return FCompactPoseBoneIndex(I); });
  Check(Rig.bValid, "rig");
  Standing();
  TurnOnTheSpot(60, 1.0);
  TurnOnTheSpot(30, 0.93);
  TurnOnTheSpot(120, 1.05);
  WalkAndStop(60);
  WalkAndStop(30);
  Ground();
  Looking(60);
  Looking(30);
  Riding();
  Face(60);
  Face(30);
  Breath();
  Hills();
  printf(Failures ? "LIVING FAIL\n" : "LIVING OK\n");
  return Failures ? 1 : 0;
}
