"""python extract.py <DAAvatarAnimInstance.cpp> [out.inc]

Pull the spring solver out of DAAvatarAnimInstance.cpp verbatim (namespace helpers, FDASpringChain, the proxy's
spring members, BuildChains and ApplySprings) so it can be compiled against ue_mock.h."""
import re
import sys
from pathlib import Path


def func(lines, name):
    i = next(i for i, l in enumerate(lines) if re.match(r"\s*void %s\(" % name, l))
    # include the doc comment above
    j = i
    while lines[j - 1].strip().startswith(("/**", "*", "//")) and lines[j - 1].strip():
        j -= 1
    depth, k, started = 0, i, False
    while True:
        depth += lines[k].count("{") - lines[k].count("}")
        if "{" in lines[k]:
            started = True
        if started and depth == 0:
            break
        k += 1
    return "\n".join(lines[j:k + 1])


MEMBERS = '''struct FDAAnimInstanceProxy
{
	FTransform SimComponentToWorld = FTransform::Identity;
	float SimDt = 0.f;
	bool bSprings = true;
	TArray<FDASpringChain> Chains;
	bool bChainsBuilt = false;
	FCompactPoseBoneIndex HeadIndex = FCompactPoseBoneIndex(INDEX_NONE);
	FCompactPoseBoneIndex NeckIndex = FCompactPoseBoneIndex(INDEX_NONE);
	FCompactPoseBoneIndex SpineIndex = FCompactPoseBoneIndex(INDEX_NONE);
	FCompactPoseBoneIndex LegIndex[2][3] = {
		{ FCompactPoseBoneIndex(INDEX_NONE), FCompactPoseBoneIndex(INDEX_NONE), FCompactPoseBoneIndex(INDEX_NONE) },
		{ FCompactPoseBoneIndex(INDEX_NONE), FCompactPoseBoneIndex(INDEX_NONE), FCompactPoseBoneIndex(INDEX_NONE) } };
	FVector LastHeadWorld = FVector::ZeroVector;
	FTransform LastSimComponentToWorld = FTransform::Identity;
	bool bHaveLastC2W = false;
	float LastSpringDt = 0.f;
	int32 StatChains = 0;
	float StatMaxDeflection = 0.f;'''


def main(source, dst="solver_extract.inc"):
    lines = Path(source).read_text(encoding="utf-8").split("\n")
    ns0 = next(i for i, l in enumerate(lines) if l.strip() == "namespace")
    ns1 = next(i for i in range(ns0, len(lines)) if lines[i] == "}")
    ch0 = next(i for i, l in enumerate(lines) if l.startswith("struct FDASpringChain"))
    ch1 = next(i for i in range(ch0, len(lines)) if lines[i] == "};")
    out = ["// generated from " + Path(source).name, *lines[ns0:ns1 + 1], *lines[ch0:ch1 + 1], MEMBERS,
           func(lines, "BuildChains"), func(lines, "ApplySprings"), "};"]
    Path(dst).write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
