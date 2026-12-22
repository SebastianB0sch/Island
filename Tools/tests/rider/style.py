"""Copy FDABikePose, the "Rider style" members and UpdateRiderStyle() out of DAMotorcycleComponent.h/.cpp verbatim,
as a small class that rider/test_style.cpp can build.

    python style.py <DAMotorcycleComponent.h> <DAMotorcycleComponent.cpp> <out.inc>
"""
import re
import sys
from pathlib import Path


def block(text, start):
    """From `start` to the closing brace in the first column."""
    at = text.index(start)
    return text[at:re.compile(r"^\};?", re.M).search(text, at).end()]


def main(header, source, out):
    header, source = (Path(p).read_text(encoding="utf-8") for p in (header, source))
    pose = re.sub(r"^\s*(GENERATED_BODY\(\)|UPROPERTY\(.*\))\s*$", "", block(header, "struct FDABikePose"), flags=re.M)
    members = header[header.index("	// Rider style (FDARiderTargets)."):header.index("	// Drivetrain (audio side")]
    style = block(source, "void UDAMotorcycleComponent::UpdateRiderStyle(")
    Path(out).write_text(
        "%s\nclass UDAMotorcycleComponent\n{\npublic:\n	bool bWasAirborne = false;\n%s\n"
        "	void UpdateRiderStyle(float DeltaTime, const FDABikePose& Pose, float Acceleration, bool bBraking);\n};\n%s\n"
        % (pose, members, style), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:4])
