// Plays the cast's takes through the complete UDAAvatarComponent and UDAAvatarAnimInstance (compiled unmodified
// against engine.h).
//   scene 1: stairs up, a curve, a jog, a stop, a turn on the spot, a chat, a wave, a jump, idling
//   scene 2: stairs down, over a slope with a stop on it, nod, shake, clap, reach, fidget, duel, tread, crawl, ride
//   scene 3: the player's walk, jog and sprint held, a stop from each, the changes between them, turns and reversals
//   scene 4: a student strolling: turning on the spot before setting off, a slight turn on the way, stops
//   scene 5: the stairs up at a jog and down at a sprint
// Scenes 3 to 5 move the way the game does: gameplay.inl holds the pawns' own speeds, settings and functions, cut out
// of the sources by gameplay.py; the movement component they drive is a stand-in (engine.h).
//   playback <takes.bin> [<out.txt> [fps [scene [body scale]]]]     prints the measurements; out: the shown poses
#include "../../../DuelAcademyIsland/Source/DuelAcademyIsland/Private/DAAvatarAnimInstance.cpp"
#include "../../../DuelAcademyIsland/Source/DuelAcademyIsland/Private/DAAvatarComponent.cpp"
#include "gameplay.inl"
#include <cstring>
#include <fstream>
#include <sstream>

static double Deg(const FQuat& a, const FQuat& b) { return (a.Inverse() * b).GetAngle() * 57.29577951; }
static int Bad = 0;
static void Check(const char* what, double v, double limit) { const bool ok = std::isfinite(v) && v <= limit; if (!ok) ++Bad; printf("  %-4s %-62s %8.2f  (limit %g)\n", ok ? "ok" : "BAD", what, v, limit); }

// the course of scenes 3 to 5: from T on, this pace (0 walk, 1 jog, 2 sprint, -1 no input) in this direction (degrees)
struct FLeg { double T; int Gait; double Yaw; const char* Name; };
static const std::vector<FLeg> Paces = {{0, -1, 0, "standing"}, {1, 1, 0, "jog from standing"}, {2, 1, 0, "jog held"}, {5, -1, 0, "stop from the jog"},
  {6.5, 0, 0, "walk from standing"}, {7.5, 0, 0, "walk held"}, {10.5, -1, 0, "stop from the walk"}, {12, 2, 0, "sprint from standing"}, {14, 2, 0, "sprint held"}, {17, -1, 0, "stop from the sprint"},
  {19, 0, 0, "walking again"}, {21, 1, 0, "walk to jog"}, {23, 2, 0, "jog to sprint"}, {25.5, 1, 0, "sprint to jog"}, {27.5, 0, 0, "jog to walk"}, {29.5, 1, 0, "jogging again"},
  {31.5, 1, 180, "reversal at a jog"}, {33.5, 2, 180, "sprinting back"}, {36, 2, 0, "reversal at a sprint"}, {38.5, 1, 90, "right angle at a jog"}, {40.5, 0, -90, "reversal at a walk"}, {43, -1, 0, "the end"}, {45, -1, 0, ""}};
static const std::vector<FLeg> Stroll = {{0, -1, 0, "standing"}, {1, 0, 170, "about turn and off"}, {4, 0, 170, "stroll held"}, {8, -1, 0, "stop"}, {10, 0, 80, "right angle and off"}, {13, 0, 105, "slight turn on the way"},
  {16, 0, -90, "about turn on the way"}, {20, -1, 0, "the end"}, {22, -1, 0, ""}};
static const std::vector<FLeg> Steps = {{0, -1, 0, "standing"}, {1, 1, 0, "upstairs at a jog"}, {5, 2, 0, "downstairs at a sprint"}, {9, -1, 0, "the end"}, {11, -1, 0, ""}};
struct FLegStats { double Slide = 0, Dist = 0, Time = 0, Astray = 0, Pure = 0; int Contacts = 0; };

int main(int argc, char** argv) {
  std::ifstream f(argv[1], std::ios::binary);      // (written by takes.py, which describes the format)
  const double Fps = argc > 3 ? std::atof(argv[3]) : 60.0, Dt = 1 / Fps;
  USkeletalMesh Mesh; int n = 0; f >> n;
  for (int i = 0; i < n; ++i) { std::string nm; int p; f >> nm >> p; Mesh.Ref.Names.push_back(nm); Mesh.Ref.Parents.push_back(p); }
  Mesh.Morphs = {"Blink", "A", "I", "U", "E", "O"};
  Assets()["SK_Anime_StudentM1"] = &Mesh;
  std::vector<UAnimSequence*> Takes; size_t Poses = 1; std::string Line; std::getline(f, Line);
  while (std::getline(f, Line) && !Line.empty()) { std::istringstream l(Line); std::string take; auto* S = new UAnimSequence; l >> take >> S->Fps >> S->Frames; S->Bones = n; Poses += S->Frames; Assets()["A_Anime_VroidC_" + take] = S; Takes.push_back(S); }
  std::vector<FPackedTransform> Stored(Poses * n);
  if (n < 1 || !f.read((char*)Stored.data(), Stored.size() * sizeof(Stored[0]))) { printf("cannot read %s\n", argv[1]); return 1; }
  for (int i = 0; i < n; ++i) Mesh.Ref.Ref.Add(Stored[i].Get());
  size_t At = n; for (UAnimSequence* S : Takes) { S->F = &Stored[At]; At += (size_t)S->Frames * n; }
  MakeAnimInstance = [] { return (UAnimInstance*)new UDAAvatarAnimInstance; };

  UWorld World; ADAStudentCharacter Student; ADAStudentNPC Stroller; Student.Setup(); Stroller.Setup();
  AFootPawn& Owner = argc > 4 && std::atoi(argv[4]) == 4 ? static_cast<AFootPawn&>(Stroller) : Student; Owner.World = &World; Owner.Tag = "Player";
  // five stairs of 16 x 32 cm from X = 420 on, then a landing
  const int Scene = argc > 4 ? std::atoi(argv[4]) : 1; const double Size = argc > 5 ? std::atof(argv[5]) : 1.0;
  // scene 2: the same stairs down from X = 200, then a 15 degree ramp up and down again
  const std::vector<FLeg>* Course = Scene == 3 ? &Paces : Scene == 4 ? &Stroll : Scene == 5 ? &Steps : nullptr;
  // scene 5: 20 stairs of 16 x 32 cm up from X = 500, a landing, and down again from X = 2300
  auto Height = [&](double x) { if (Scene == 3 || Scene == 4) return 0.0; if (Scene == 5) return x < 500 ? 0.0 : x < 2300 ? std::min(20.0, std::floor((x - 500) / 32) + 1) * 16 : std::max(0.0, 19 - std::floor((x - 2300) / 32)) * 16;
    if (Scene == 2) return x < 200 ? 80.0 : x < 328 ? 64.0 - 16.0 * std::floor((x - 200) / 32) : x < 500 ? 0.0 : x < 800 ? (x - 500) * 0.268 : x < 900 ? 80.4 : x < 1200 ? (1200 - x) * 0.268 : 0.0;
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
  FVector LastBall[2]; FQuat LastRot[2]; double DownTime[2] = {0, 0}, Slid[2] = {0, 0}; std::vector<FVector> P1, P2, Q1; FTransform Was1;
  std::vector<FLegStats> Legs(Course ? Course->size() : 0); size_t Leg = 0;
  const double Length = Course ? Course->back().T : Scene == 2 ? 52 : 30; const int Total = (int)(Length * Fps); size_t Gesture = 0;
  for (int k = 0; k < Total; ++k) {
    const double t = k * Dt;
    double Want = 0, YawRate = 0;
    if (t > 1.5 && t < 9.5) Want = t < 6.5 ? Student.WalkSpeed : Student.JogSpeed;
    if (t > 7.0 && t < 8.2) YawRate = 90;                  // a curve in the jog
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
    if (Course) {
      while (Leg + 1 < Course->size() && t >= (*Course)[Leg + 1].T) ++Leg;
      const FLeg& G = (*Course)[Leg]; const FVector Way(std::cos(G.Yaw / 57.29577951), std::sin(G.Yaw / 57.29577951), 0);
      if (&Owner == &Student) {
        // the keys: the walk toggle, the sprint key and the stick; then movement, then the pawn's tick
        Student.bWalkToggle = G.Gait == 0; Student.bSprinting = G.Gait == 2;
        if (G.Gait >= 0) Student.AddMovementInput(Way, 1);
        Student.Step((float)Dt); Student.UpdateFootPace(Student.Move, (float)Dt);
      } else { Stroller.Step((float)Dt); if (G.Gait >= 0) Stroller.WalkTowards(Way, (float)Dt); }
      FLegStats& Now = Legs[Leg]; const double V = Owner.Velocity.Size2D(); Now.Dist += V * Dt; Now.Time += Dt;
      if (V > 1 && std::fabs(FMath::FindDeltaAngleDegrees((float)Owner.GetActorRotation().Yaw, (float)Owner.Velocity.Rotation().Yaw)) > 60) Now.Astray += V * Dt;
    } else { Owner.Velocity = Dir * Speed; Owner.Where.T += Owner.Velocity * Dt; }
    if (Scene == 1 && t > 20.5 && !Jumped) { Jumped = true; Air = true; VZ = FootJumpZVelocity; }
    const double Gz = Height(Owner.Where.T.X);
    if (Air) { VZ -= 980 * Dt; Z += VZ * Dt; if (Z <= Gz) { Z = Gz; Air = false; } } else Z = Gz;
    // (the capsule itself takes off at full speed: that is the game's, not the pose's)
    if (Air && !WasAir) Event = k;
    if (!Air && WasAir) Landed = k;       // the legs do take the impact
    WasAir = Air;
    Owner.Velocity.Z = Air ? VZ : 0; Owner.Where.T.Z = Z; Owner.Move.bFalling = Air;
    if (!Course) Owner.Where.R = FRotator(0, Yaw, 0).Quaternion();
    double FloorZ = 0; Owner.Move.CurrentFloor.bBlockingHit = !Air && World.Ground(Owner.Where.T, FloorZ, Owner.Move.CurrentFloor.HitResult.ImpactNormal);
    const bool Chat = Scene == 1 && t > 13 && t < 18;
    if (Scene == 1 && t > 12.6 && t < 18.5) A.SetLookAt(Owner.Where.T + Dir * 160 + FVector(Dir.Y, -Dir.X, 0) * 90 + FVector(0, 0, 160), true); else A.SetLookAt(FVector(), false);
    A.SetTalking(Chat);
    if (Scene == 1 && t > 18.4 && !Waved) { Waved = A.PlayGesture("Wave"); }
    A.TickComponent((float)Dt, LEVELTICK_All, nullptr);
    Skel->TickPose((float)Dt);

    const FTransform W = Skel->GetComponentTransform();
    auto* I = Skel->GetAnimInstance();
    if (Course && (*Course)[Leg].Gait >= 0) { auto* Gaits = static_cast<UDAAvatarAnimInstance*>(I); const float Share[3] = {Gaits->WalkBlend, Gaits->RunBlend, Gaits->SprintBlend}; Legs[Leg].Pure += Share[(*Course)[Leg].Gait] * Dt; }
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
      if (Course) { FLegStats& Now = Legs[Leg]; Now.Slide = std::max(Now.Slide, Slid[s]); if (DownTime[s] > 0.03 && DownTime[s] - Dt <= 0.03) ++Now.Contacts; }
      if (Slid[s] > Slide) { Slide = Slid[s]; SlideT = t; }
      LastBall[s] = B;
    }
    // pops: a joint whose speed jumps within one frame. (On a course the pawn brakes and turns as the game does, at full
    // rate from one frame to the next: what a figure frozen on the capsule would do as well is not the pose's.)
    std::vector<FVector> P; for (int b : Body) P.push_back(W.TransformPosition(Skel->CS[b].T));
    if (Scene == 2 && std::fabs(t - 44) < 0.1) { P1 = P2 = P; continue; }      // (the avatar is moved onto the bike)
    std::vector<FVector> Q0(Body.size()); if (Q1.empty()) { Q1 = Q0; Was1 = Owner.Where; }
    if (k > 30) for (size_t b = 0; b < Body.size(); ++b) { FVector J = (P[b] - P1[b]) - (P1[b] - P2[b]); if (Course) { FVector Rigid = Owner.Where.TransformPosition(Was1.InverseTransformPosition(P1[b])) - P1[b]; Rigid.Z = 0; J = J - (Rigid - Q1[b]); Q0[b] = Rigid; } if (k - Event < 3) J.Z = 0; if (k - Landed < 3 && b >= 11) continue; const double Jerk = J.Size() / Dt; if (Jerk > SnapMax) { SnapMax = Jerk; SnapT = t; SnapB = Mesh.Ref.Names[Body[b]]; } }
    P2 = P1; P1 = P; Q1 = Q0; Was1 = Owner.Where; if (k == 0) P2 = P1;
    for (int s = 0; s < 2; ++s) { FVector q[3]; for (int j = 0; j < 3; ++j) q[j] = Skel->CS[Body[11 + s * 3 + j]].T; Knee = std::max(Knee, (double)BendAngle(q[0], q[1], q[2])); }
  }
  const double Slow = std::max(1.0, 60 * Dt);      // (more happens within a longer frame)
  printf("scene %d at %g fps, body scale %g\n", Scene, Fps, Size);
  printf("  (worst: slide at %.2f s, sink at %.2f s, jump in speed at %.2f s in %s)\n", SlideT, SinkT, SnapT, SnapB.c_str());
  Check("a shoe slides during one contact with the ground at most (cm)", Slide, 2.5);
  Check("a shoe sinks into the ground at most (cm)", Sink, 4.5 * Slow);
  // Scene 3: a shoe set down in the middle of an about turn stops from the speed the turn gives it, 540 degrees / s at
  // 45 cm from the axis = 420 cm/s. Scene 5: a runner's foot crosses a 16 cm riser every three frames and has to be up
  // on it, or down, by then (the old 420 cm/s run did it in 400, with the shoe 11 cm deep in the stair).
  Check("a joint's speed changes within a frame by at most (cm/s)", SnapMax, (Scene == 5 ? 950 : Scene == 3 ? 480 : 380) * Slow);
  Check("knees bend at most (degrees)", Knee, 150);
  if (Course) {
    printf("  %-26s %9s %9s %10s %11s %11s\n", "", "slide cm", "cm/s", "steps/min", "astray cm", "own clip %");
    for (size_t i = 0; i + 1 < Course->size(); ++i) {
      const FLeg& G = (*Course)[i]; const FLegStats& L = Legs[i]; const double Mean = L.Dist / std::max(L.Time, 1e-6);
      printf("  %-26s %9.2f %9.1f %10.0f %11.1f %11.0f\n", G.Name, L.Slide, Mean, L.Contacts / L.Time * 60, L.Astray, 100 * L.Pure / std::max(L.Time, 1e-6));
      // (walking off at once, a student would do the first half metre of an about turn backwards)
      if (Scene == 4) Check("... travels turned away from where it is going (cm)", L.Astray, 3);
      if (std::strstr(G.Name, "held")) {
        const double Pace = Scene == 4 ? Stroller.StrollSpeed : G.Gait == 0 ? Student.WalkSpeed : G.Gait == 1 ? Student.JogSpeed : Student.SprintSpeed;
        Check("... held speed off its pace by at most (cm/s)", std::fabs(Mean - Pace), 0.01 * Pace);
        // (a slide is only measured on a shoe that is down: without contacts the figure above would mean nothing)
        Check("... steps whose contact went unseen", std::max(0.0, 90 * L.Time / 60 - L.Contacts), 0);
        // (the foot lock hides a clip played at the wrong speed from the slide above, so the blend is checked itself; the
        // pawn's paces are those of the protagonists' sizes, everyone else only strolls)
        if (Scene == 3 && Size > 0.95 && Size < 0.999) Check("... of the pose is not the pace's own clip (%)", 100 - 100 * L.Pure / L.Time, 15);
      }
    }
  }
  if (Scene == 3) {
    int Wrong = 0;                                  // inside?, sprint held?, walk toggled? -> 0 walk, 1 jog, 2 sprint
    const int Rules[8][4] = {{0, 0, 0, 1}, {0, 0, 1, 0}, {0, 1, 0, 2}, {0, 1, 1, 2}, {1, 0, 0, 0}, {1, 0, 1, 0}, {1, 1, 0, 1}, {1, 1, 1, 1}};
    for (const auto& Q : Rules) Wrong += ADAStudentCharacter::FootGaitFor(Q[0], Q[1], Q[2]) != Q[3];
    Check("wrong paces for indoors / sprint key / walk toggle", Wrong, 0);
    // a gateway is run through, a room is walked in, and jogged in with the sprint key
    ADAStudentCharacter Guest; Guest.Setup(); Guest.bIndoors = true; float Pace[3];
    Guest.UpdateFootPace(Guest.Move, 0.1f); Pace[0] = Guest.Move.MaxWalkSpeed;
    for (int i = 0; i < 20; ++i) Guest.UpdateFootPace(Guest.Move, 0.1f);
    Pace[1] = Guest.Move.MaxWalkSpeed; Guest.bSprinting = true; Guest.UpdateFootPace(Guest.Move, 0.1f); Pace[2] = Guest.Move.MaxWalkSpeed;
    Check("paces under a roof off jog, walk, jog (cm/s)", std::fabs(Pace[0] - Guest.JogSpeed) + std::fabs(Pace[1] - Guest.WalkSpeed) + std::fabs(Pace[2] - Guest.JogSpeed), 0.1);
    // full speed up to 45 degrees off the body, 0.35 of it when the wish is behind the back
    double Off = 0;
    for (const double Way : {0.0, 44.0, -44.0, 180.0, -130.0}) {
      ADAStudentCharacter Turner; Turner.Setup(); Turner.Last = FVector(std::cos(Way / 57.29577951), std::sin(Way / 57.29577951), 0); Turner.UpdateFootPace(Turner.Move, (float)Dt);
      Off = std::max(Off, std::fabs(Turner.Move.MaxWalkSpeed - Turner.JogSpeed * (std::fabs(Way) < 45 ? 1.0 : 0.35)));
    }
    Check("speed kept in a turn off the rule (cm/s)", Off, 0.5);
    // up a hill of 20 degrees at 0.71 of the jog, down it at 0.87, waist-deep in water at 0.42; level again: the full jog
    double Hill = 0;
    struct FCase { double X, Water, Share; };      // the ground's normal along the way, cm of water, share of the jog
    for (const FCase& Q : {FCase{-0.342, 0, 0.714}, FCase{0.342, 0, 0.871}, FCase{0, 95, 0.42}, FCase{0, 0, 1.0}}) {
      static ADAStudentCharacter Walker; static bool Once = (Walker.Setup(), true); (void)Once;
      Walker.Last = FVector(1, 0, 0); Walker.WadeDepth = (float)Q.Water; Walker.Move.CurrentFloor.bBlockingHit = true;
      Walker.Move.CurrentFloor.HitResult.ImpactNormal = FVector(Q.X, 0, std::sqrt(1 - Q.X * Q.X));
      for (int i = 0; i < 200; ++i) Walker.UpdateFootPace(Walker.Move, (float)Dt * 2);
      Hill = std::max(Hill, std::fabs(Walker.Move.MaxWalkSpeed / Walker.JogSpeed - Q.Share));
    }
    Check("pace on hills and in water off the rule (share)", Hill, 0.01);
  }
  if (!Course || Length > 25) Check("seconds between blinks", Length / std::max(Blinks, 0.01), 8);
  if (Scene == 1) Check("the mouth stays shut while talking (1 = shut)", 1 - Mouth, 0.7);
  printf(Bad ? "PLAYBACK FAIL\n" : "PLAYBACK OK\n");
  return Bad != 0;
}
