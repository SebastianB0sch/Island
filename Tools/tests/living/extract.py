"""python extract.py <DAAvatarAnimInstance.h> <DAAvatarAnimInstance.cpp> [out.inc]

Pull the DARiderIK and DABodyIK namespaces out of the anim instance verbatim (between their marker comments), so the
foot, head and eye solvers can be compiled against Tools/tests/springs/ue_mock.h together with DALivingMotion.h."""
import sys
from pathlib import Path


def block(path, begin, end):
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    i = next(i for i, l in enumerate(lines) if l.startswith(begin))
    j = next(j for j in range(i, len(lines)) if lines[j].startswith(end))
    return lines[i:j + 1]


def main(header, source, dst="body_extract.inc"):
    out = ["// generated from %s and %s" % (Path(header).name, Path(source).name)]
    out += block(header, "// ---- rider IK targets begin", "// ---- rider IK targets end")
    out += block(source, "// ---- rider IK begin", "// ---- rider IK end")
    out += block(source, "// ---- body IK begin", "// ---- body IK end")
    Path(dst).write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
