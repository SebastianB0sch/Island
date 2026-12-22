// Plays the cast's takes through the complete UDAAvatarComponent and UDAAvatarAnimInstance (compiled unmodified
// against engine.h): stairs up, a curve, a sprint, a stop, a turn on the spot, a chat, a wave, a jump, idling.
//   playback <takes.txt> [<out.txt> [fps]]     prints the measurements; out: the shown poses, for rendering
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
  auto Height = [](double x) { return x < 420 ? 0.0 : std::min(5.0, std::floor((x - 420) / 32) + 1) * 16.0; };
  World.Ground = [&](const FVector& p, double& z, FVector& nrm) { z = Height(p.X); nrm = FVector(0, 0, 1); return true; };
  UDAAvatarComponent A; A.Owner = &Owner; A.bShowDuelDisk = false; A.BeginPlay();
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
  const int Total = (int)(30 * Fps);
  for (int k = 0; k < Total; ++k) {
    const double t = k * Dt;
    double Want = 0, YawRate = 0;
    if (t > 1.5 && t < 9.5) Want = t < 6.5 ? 150 : 420;
    if (t > 7.0 && t < 8.2) YawRate = 90;                  // a curve in the sprint
    if (t > 11.0 && t < 12.2) YawRate = 150;               // turning round on the spot
    if (t > 28) Want = 60;                                 // strolling off
    const double Acc = Want > Speed ? 600 : 900; Speed += std::min(std::max(Want - Speed, -Acc * Dt), Acc * Dt);
    Yaw += YawRate * Dt;
    const FVector Dir(std::cos(Yaw / 57.29577951), std::sin(Yaw / 57.29577951), 0);
    Owner.Velocity = Dir * Speed; Owner.Where.T += Owner.Velocity * Dt;
    if (t > 20.5 && !Jumped) { Jumped = true; Air = true; VZ = 420; }
    const double Gz = Height(Owner.Where.T.X);
    if (Air) { VZ -= 980 * Dt; Z += VZ * Dt; if (Z <= Gz) { Z = Gz; Air = false; } } else Z = Gz;
    // (the capsule itself takes off at full speed: that is the game's, not the pose's)
    if (Air && !WasAir) Event = k;
    if (!Air && WasAir) Landed = k;       // the legs do take the impact
    WasAir = Air;
    Owner.Velocity.Z = Air ? VZ : 0; Owner.Where.T.Z = Z; Owner.Move.bFalling = Air;
    Owner.Where.R = FRotator(0, Yaw, 0).Quaternion();
    const bool Chat = t > 13 && t < 18;
    if (t > 12.6 && t < 18.5) A.SetLookAt(Owner.Where.T + Dir * 160 + FVector(Dir.Y, -Dir.X, 0) * 90 + FVector(0, 0, 160), true); else A.SetLookAt(FVector(), false);
    A.SetTalking(Chat);
    if (t > 18.4 && !Waved) { Waved = A.PlayGesture("Wave"); }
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
      const FVector B = (Skel->CS[Ball[s]] * W).T; const double Over = B.Z - BallRest - Height(B.X);
      if (!Air && t > 0.5 && -Over > Sink) { Sink = -Over; SinkT = t; }
      const bool Down = !Air && std::fabs(Over) < 0.4; DownTime[s] = Down ? DownTime[s] + Dt : 0;
      FVector M = B - LastBall[s]; M.Z = 0;
      if (DownTime[s] > 0.05 && t > 0.5 && M.Size() / Dt > 8) Slid[s] += M.Size();
      if (DownTime[s] <= 0) Slid[s] = 0;
      if (Slid[s] > Slide) { Slide = Slid[s]; SlideT = t; }
      LastBall[s] = B;
    }
    // pops: a joint whose speed jumps within one frame
    std::vector<FVector> P; for (int b : Body) P.push_back(W.TransformPosition(Skel->CS[b].T));
    if (k > 30) for (size_t b = 0; b < Body.size(); ++b) { FVector J = (P[b] - P1[b]) - (P1[b] - P2[b]); if (k - Event < 3) J.Z = 0; if (k - Landed < 3 && b >= 11) continue; const double Jerk = J.Size() / Dt; if (Jerk > SnapMax) { SnapMax = Jerk; SnapT = t; SnapB = Mesh.Ref.Names[Body[b]]; } }
    P2 = P1; P1 = P; if (k == 0) P2 = P1;
    for (int s = 0; s < 2; ++s) { const char* Nm[3] = {s ? "thigh_r" : "thigh_l", s ? "calf_r" : "calf_l", s ? "foot_r" : "foot_l"}; FVector q[3]; for (int j = 0; j < 3; ++j) q[j] = Skel->CS[Mesh.Ref.FindBoneIndex(Nm[j])].T; Knee = std::max(Knee, (double)BendAngle(q[0], q[1], q[2])); }
  }
  const double Slow = std::max(1.0, 60 * Dt);      // (more happens within a longer frame)
  printf("playback at %g fps\n", Fps);
  printf("  (worst: slide at %.2f s, sink at %.2f s, jump in speed at %.2f s in %s)\n", SlideT, SinkT, SnapT, SnapB.c_str());
  Check("a shoe slides during one contact with the ground at most (cm)", Slide, 2.5);
  Check("a shoe sinks into the ground at most (cm)", Sink, 4 * Slow);
  Check("a joint's speed changes within a frame by at most (cm/s)", SnapMax, 380 * Slow);
  Check("knees bend at most (degrees)", Knee, 145);
  Check("seconds between blinks", 30 / std::max(Blinks, 0.01), 8);
  Check("the mouth stays shut while talking (1 = shut)", 1 - Mouth, 0.7);
  printf(Bad ? "PLAYBACK FAIL\n" : "PLAYBACK OK\n");
  return Bad != 0;
}
