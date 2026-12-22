// Plays the cast's takes through the complete UDAAvatarComponent and UDAAvatarAnimInstance (compiled unmodified
// against engine.h).
//   scene 1: stairs up, a curve, a sprint, a stop, a turn on the spot, a chat, a wave, a jump, idling
//   scene 2: stairs down, over a slope with a stop on it, nod, shake, clap, reach, fidget, duel, tread, crawl, ride
//   playback <takes.txt> [<out.txt> [fps [scene [body scale]]]]     prints the measurements; out: the shown poses
#include "../../../DuelAcademyIsland/Source/DuelAcademyIsland/Private/DAAvatarAnimInstance.cpp"
#include "../../../DuelAcademyIsland/Source/DuelAcademyIsland/Private/DAAvatarComponent.cpp"
#include <fstream>

static FTransform Read(std::istream& f) { FTransform t; f >> t.R.X >> t.R.Y >> t.R.Z >> t.R.W >> t.T.X >> t.T.Y >> t.T.Z; return t; }
static double Deg(const FQuat& a, const FQuat& b) { return (a.Inverse() * b).GetAngle() * 57.29577951; }
static int Bad = 0;
static void Check(const char* what, double v, double limit) { const bool ok = std::isfinite(v) && v <= limit; if (!ok) ++Bad; printf("  %-4s %-62s %8.2f  (limit %g)\n", ok ? "ok" : "BAD", what, v, limit); }

int main(int argc, char** argv) {
  std::ifstream f(argv[1]);
  const double Fps = argc > 3 ? std::atof(argv[3]) : 60.0, Dt = 1 / Fps;
  USkeletalMesh Mesh; int n; f >> n;
  for (int i = 0; i < n; ++i) { std::string nm; int p; f >> nm >> p; Mesh.Ref.Names.push_back(nm); Mesh.Ref.Parents.push_back(p); Mesh.Ref.Ref.Add(Read(f)); }
  Mesh.Morphs = {"Blink", "A", "I", "U", "E", "O"};
  Assets()["SK_Anime_StudentM1"] = &Mesh;
  std::string take; double tf; int frames;
  while (f >> take >> tf >> frames) { auto* S = new UAnimSequence; S->Fps = tf; S->F.assign(frames, {}); for (auto& fr : S->F) for (int i = 0; i < n; ++i) fr.push_back(Read(f)); Assets()["A_Anime_VroidC_" + take] = S; }
  MakeAnimInstance = [] { return (UAnimInstance*)new UDAAvatarAnimInstance; };

  UWorld World; ACharacter Owner; Owner.World = &World; Owner.Tag = "Player";
  // five stairs of 16 x 32 cm from X = 420 on, then a landing
  const int Scene = argc > 4 ? std::atoi(argv[4]) : 1; const double Size = argc > 5 ? std::atof(argv[5]) : 1.0;
  // scene 2: the same stairs down from X = 200, then a 15 degree ramp up and down again
  auto Height = [&](double x) { if (Scene == 2) return x < 200 ? 80.0 : x < 328 ? 64.0 - 16.0 * std::floor((x - 200) / 32) : x < 500 ? 0.0 : x < 800 ? (x - 500) * 0.268 : x < 900 ? 80.4 : x < 1200 ? (1200 - x) * 0.268 : 0.0;
    return x < 420 ? 0.0 : std::min(5.0, std::floor((x - 420) / 32) + 1) * 16.0; };
  World.Ground = [&](const FVector& p, double& z, FVector& nrm) { z = Height(p.X); const double Rise = Scene == 2 && p.X > 500 && p.X < 1200 && (p.X < 800 || p.X > 900) ? (p.X < 800 ? 0.268 : -0.268) : 0; nrm = FVector(-Rise, 0, 1).GetSafeNormal(); return true; };
  USceneComponent Mount; Mount.Owner = &Owner;
  UDAAvatarComponent A; A.Owner = &Owner; A.bShowDuelDisk = false; A.BodyScale = (float)Size; A.BeginPlay();
  USkeletalMeshComponent* Skel = LastSkel;
  if (!Skel) { printf("no mesh\n"); return 1; }
  std::ofstream out; if (argc > 2) out.open(argv[2]);
  if (out) out << n << "\n";

  const int Ball[2] = {Mesh.Ref.FindBoneIndex("ball_l"), Mesh.Ref.FindBoneIndex("ball_r")};
  std::vector<int> Body; for (const char* b : {"pelvis", "spine_01", "spine_03", "neck_01", "head", "upperarm_l", "lowerarm_l", "hand_l", "upperarm_r", "lowerarm_r", "hand_r", "thigh_l", "calf_l", "foot_l", "thigh_r", "calf_r", "foot_r"}) Body.push_back(Mesh.Ref.FindBoneIndex(b));
  std::vector<double> Rest; for (int b : Body) Rest.push_back(FAnimationRuntime::GetComponentSpaceTransformRefPose(Mesh.Ref, b).T.Z);
  const double BallRest = FAnimationRuntime::GetComponentSpaceTransformRefPose(Mesh.Ref, Ball[0]).T.Z;
  double Yaw = 0, Speed = 0, Z = 0, VZ = 0; int Event = -9, Landed = -9; bool WasAir = false, Air = false, Waved = false, Jumped = false;
  double Slide = 0, Sink = 0, SnapMax = 0, SnapT = 0, SinkT = 0, SlideT = 0, Knee = 0, Blinks = 0, Mouth = 0; std::string SnapB; bool Lid = false;
  FVector LastBall[2]; FQuat LastRot[2]; double DownTime[2] = {0, 0}, Slid[2] = {0, 0}; std::vector<FQuat> R1, R2; std::vector<FVector> P1, P2;
  const double Length = Scene == 2 ? 52 : 30; const int Total = (int)(Length * Fps); size_t Gesture = 0;
  for (int k = 0; k < Total; ++k) {
    const double t = k * Dt;
    double Want = 0, YawRate = 0;
    if (t > 1.5 && t < 9.5) Want = t < 6.5 ? 150 : 420;
    if (t > 7.0 && t < 8.2) YawRate = 90;                  // a curve in the sprint
    if (t > 11.0 && t < 12.2) YawRate = 150;               // turning round on the spot
    if (t > 28) Want = 60;                                 // strolling off
    const bool Swim = Scene == 2 && t > 33 && t < 42, Ride = Scene == 2 && t > 44;
    if (Scene == 2) {
      YawRate = 0; Want = (t > 1 && t < 7.8) || (t > 10 && t < 12) ? 150 : t > 35.5 && t < 39.5 ? 125 : 0;
      A.SwimAlpha = FMath::FInterpTo(A.SwimAlpha, Swim ? 1.f : 0.f, (float)Dt, 5.f);      // as ADAStudentCharacter does
      A.DuelPoseAlpha = FMath::FInterpTo(A.DuelPoseAlpha, t > 27.5 && t < 32 ? 1.f : 0.f, (float)Dt, 6.f);
      const struct { double T; const char* N; } Plan[] = {{13, "Yes"}, {15, "No"}, {17.5, "Clap"}, {21, "Interact"}, {23, "Fidget1"}};
      if (Gesture < 5 && t > Plan[Gesture].T) { if (!A.PlayGesture(Plan[Gesture].N)) { printf("  BAD  gesture %s refused\n", Plan[Gesture].N); ++Bad; } ++Gesture; }
      A.RideAlpha = Ride ? 1.f : 0.f;
      if (Ride) {
        A.Parent = &Mount; FDARiderTargets R; R.bValid = true;
        const float Tuck = DALiving::Smooth01((float)(t - 46)) * (1 - DALiving::Smooth01((float)(t - 48))), Down = DALiving::Smooth01((float)(t - 49.5) / 0.6f);
        R.Seat = FVector(3.8, -6 * Down, 95 - 2 * Down); R.GripLeft = FVector(47, -32.3, 118.3); R.GripRight = FVector(47, 32.3, 118.3); R.PegLeft = FVector(19, -16.2, 39.4); R.PegRight = FVector(19, 16.2, 39.4);
        R.GroundLeft = FVector(8, -36, 0); R.FootDown = Down; R.Tuck = Tuck; R.BodyRoll = 8 * std::sin((float)t); A.SetRideTargets(R);
      }
    }
    const double Acc = Want > Speed ? 600 : 900; Speed += std::min(std::max(Want - Speed, -Acc * Dt), Acc * Dt);
    Yaw += YawRate * Dt;
    const FVector Dir(std::cos(Yaw / 57.29577951), std::sin(Yaw / 57.29577951), 0);
    Owner.Velocity = Dir * Speed; Owner.Where.T += Owner.Velocity * Dt;
    if (Scene == 1 && t > 20.5 && !Jumped) { Jumped = true; Air = true; VZ = 420; }
    const double Gz = Height(Owner.Where.T.X);
    if (Air) { VZ -= 980 * Dt; Z += VZ * Dt; if (Z <= Gz) { Z = Gz; Air = false; } } else Z = Gz;
    // (the capsule itself takes off at full speed: that is the game's, not the pose's)
    if (Air && !WasAir) Event = k;
    if (!Air && WasAir) Landed = k;       // the legs do take the impact
    WasAir = Air;
    Owner.Velocity.Z = Air ? VZ : 0; Owner.Where.T.Z = Z; Owner.Move.bFalling = Air;
    Owner.Where.R = FRotator(0, Yaw, 0).Quaternion();
    const bool Chat = Scene == 1 && t > 13 && t < 18;
    if (Scene == 1 && t > 12.6 && t < 18.5) A.SetLookAt(Owner.Where.T + Dir * 160 + FVector(Dir.Y, -Dir.X, 0) * 90 + FVector(0, 0, 160), true); else A.SetLookAt(FVector(), false);
    A.SetTalking(Chat);
    if (Scene == 1 && t > 18.4 && !Waved) { Waved = A.PlayGesture("Wave"); }
    A.TickComponent((float)Dt, LEVELTICK_All, nullptr);
    Skel->TickPose((float)Dt);

    const FTransform W = Skel->GetComponentTransform();
    auto* I = Skel->GetAnimInstance();
    const bool L = I->Morph["Blink"] > 0.7f; if (L && !Lid) ++Blinks; Lid = L;
    if (Chat) Mouth = std::max(Mouth, (double)std::max({I->Morph["A"], I->Morph["I"], I->Morph["U"], I->Morph["E"], I->Morph["O"]}));
    if (out) { out << t << " " << W.R.X << " " << W.R.Y << " " << W.R.Z << " " << W.R.W << " " << W.T.X << " " << W.T.Y << " " << W.T.Z << " " << I->Morph["Blink"]; for (const char* v : {"A", "I", "U", "E", "O"}) out << " " << I->Morph[v]; out << "\n";
      for (int b = 0; b < n; ++b) { const FTransform& c = Skel->CS[b]; out << c.R.X << " " << c.R.Y << " " << c.R.Z << " " << c.R.W << " " << c.T.X << " " << c.T.Y << " " << c.T.Z << "\n"; } }
    // shoes against the ground they stand on
    for (int s = 0; s < 2; ++s) {
      const FVector B = (Skel->CS[Ball[s]] * W).T; const double Over = B.Z - BallRest * Size - Height(B.X); const bool Feet = !Ride && A.SwimAlpha < 0.02f && !Air;
      if (Feet && t > 0.5 && -Over > Sink) { Sink = -Over; SinkT = t; }
      const bool Down = Feet && std::fabs(Over) < 0.4; DownTime[s] = Down ? DownTime[s] + Dt : 0;
      FVector M = B - LastBall[s]; M.Z = 0;
      if (DownTime[s] > 0.05 && t > 0.5 && M.Size() / Dt > 8) Slid[s] += M.Size();
      if (DownTime[s] <= 0) Slid[s] = 0;
      if (Slid[s] > Slide) { Slide = Slid[s]; SlideT = t; }
      LastBall[s] = B;
    }
    // pops: a joint whose speed jumps within one frame
    std::vector<FVector> P; for (int b : Body) P.push_back(W.TransformPosition(Skel->CS[b].T));
    if (Scene == 2 && std::fabs(t - 44) < 0.1) { P1 = P2 = P; continue; }      // (the avatar is moved onto the bike)
    if (k > 30) for (size_t b = 0; b < Body.size(); ++b) { FVector J = (P[b] - P1[b]) - (P1[b] - P2[b]); if (k - Event < 3) J.Z = 0; if (k - Landed < 3 && b >= 11) continue; const double Jerk = J.Size() / Dt; if (Jerk > SnapMax) { SnapMax = Jerk; SnapT = t; SnapB = Mesh.Ref.Names[Body[b]]; } }
    P2 = P1; P1 = P; if (k == 0) P2 = P1;
    for (int s = 0; s < 2; ++s) { const char* Nm[3] = {s ? "thigh_r" : "thigh_l", s ? "calf_r" : "calf_l", s ? "foot_r" : "foot_l"}; FVector q[3]; for (int j = 0; j < 3; ++j) q[j] = Skel->CS[Mesh.Ref.FindBoneIndex(Nm[j])].T; Knee = std::max(Knee, (double)BendAngle(q[0], q[1], q[2])); }
  }
  const double Slow = std::max(1.0, 60 * Dt);      // (more happens within a longer frame)
  printf("scene %d at %g fps, body scale %g\n", Scene, Fps, Size);
  printf("  (worst: slide at %.2f s, sink at %.2f s, jump in speed at %.2f s in %s)\n", SlideT, SinkT, SnapT, SnapB.c_str());
  Check("a shoe slides during one contact with the ground at most (cm)", Slide, 2.5);
  Check("a shoe sinks into the ground at most (cm)", Sink, 4.5 * Slow);
  Check("a joint's speed changes within a frame by at most (cm/s)", SnapMax, 380 * Slow);
  Check("knees bend at most (degrees)", Knee, 150);
  Check("seconds between blinks", Length / std::max(Blinks, 0.01), 8);
  if (Scene == 1) Check("the mouth stays shut while talking (1 = shut)", 1 - Mouth, 0.7);
  printf(Bad ? "PLAYBACK FAIL\n" : "PLAYBACK OK\n");
  return Bad != 0;
}
