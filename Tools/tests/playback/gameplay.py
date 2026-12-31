"""Cut the pieces of the two pawns that decide how they move on foot out of the module's sources, verbatim, for
playback.cpp: the speeds and constants, the movement set up in the constructors, and the functions that pick the pace
and turn a student before the walk. The whole pawns would need half the engine; a copy in the test would go stale.

    python gameplay.py <module dir> <out.inl>
"""
import re
import sys
from pathlib import Path

# what the stand-in of the movement component has (engine.h)
MOVE = ("RotationRate", "MaxWalkSpeed", "MinAnalogWalkSpeed", "MaxAcceleration", "BrakingDecelerationWalking", "GroundFriction",
        "BrakingFriction", "BrakingFrictionFactor", "bUseSeparateBrakingFriction", "bOrientRotationToMovement")


def one(pattern, text, what):
    found = re.findall(pattern, text, re.M | re.S)
    if len(found) != 1:
        raise ValueError("gameplay.py: %s found %d times (moved or renamed?)" % (what, len(found)))
    return found[0]


def body(cls, name, text):
    return one(r"^[\w ]+ %s::%s\([^\n]*\)\n\{\n.*?^\}\n" % (cls, name), text, cls + "::" + name)


def member(name, text):
    return one(r"^\tfloat %s = [\d.]+f;$" % name, text, name)


def setup(cls, text):
    ctor = one(r"^%s::%s\(\)\n\{\n.*?^\}\n" % (cls, cls), text, cls + "'s constructor")
    lines = re.findall(r"^\t(Move->(?:%s) = [^;]+;)" % "|".join(MOVE), ctor, re.M)
    if len(lines) < 5:
        raise ValueError("gameplay.py: only %d movement settings in %s" % (len(lines), cls))
    return "\tvoid Setup() { UCharacterMovementComponent* Move = GetCharacterMovement();\n\t\t%s }\n" % "\n\t\t".join(lines)


def main(module, out):
    module = Path(module)

    def read(name):
        return (module / name).read_text(encoding="utf-8").replace("\r\n", "\n")
    player_h, player = read("Public/DAStudentCharacter.h"), read("Private/DAStudentCharacter.cpp")
    npc_h, npc = read("Public/DAStudentNPC.h"), read("Private/DAStudentNPC.cpp")
    text = ["// written by gameplay.py\nnamespace {\n"]
    text += [c + "\n" for c in re.findall(r"^\t((?:const|constexpr) float (?:Foot|Indoor|Turn)\w+ = [^;]+;)", player + npc, re.M)]
    text.append("}\nstruct ADAStudentCharacter : AFootPawn {\n")
    text += [member(n, player_h) + "\n" for n in ("WalkSpeed", "JogSpeed", "SprintSpeed")]
    text.append("\tbool bIndoors = false, bInInterior = false, bSprinting = false, bWalkToggle = false; float IndoorTime = 0, GroundGrade = 0, GroundGradeSpeed = 0, WadeDepth = 0; FString TourGait;\n"
                "\tstatic int32 FootGaitFor(bool, bool, bool); static float TurnSpeedScale(float); void UpdateFootPace(UCharacterMovementComponent&, float);\n")
    text.append(setup("ADAStudentCharacter", player) + "};\n")
    text += [body("ADAStudentCharacter", n, player) for n in ("FootGaitFor", "TurnSpeedScale", "UpdateFootPace")]
    text.append("struct ADAStudentNPC : AFootPawn {\n" + member("StrollSpeed", npc_h)
                + "\n\tbool bTurning = false; bool WalkTowards(const FVector&, float); void SetWalking(bool) {}\n" + setup("ADAStudentNPC", npc) + "};\n")
    text.append(body("ADAStudentNPC", "WalkTowards", npc))
    Path(out).write_text("".join(text), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
