"""Write the include files the playback build needs: every engine header the module's files include becomes a forward
to engine.h, every *.generated.h gets the GENERATED_BODY() the Unreal header tool would have written.

    python headers.py <module dir> <out dir>
"""
import re
import sys
from pathlib import Path

FILES = ("Public/DATypes.h", "Public/DAAvatarAnimInstance.h", "Public/DAAvatarComponent.h", "Public/DALivingMotion.h",
         "Private/DAAvatarAnimInstance.cpp", "Private/DAAvatarComponent.cpp")


def main(module, out):
    module, out = Path(module), Path(out)
    for name in FILES:
        text = (module / name).read_text(encoding="utf-8")
        for inc in re.findall(r'^#include "([^"]+)"', text, re.M):
            if (module / "Public" / inc).exists():
                continue
            body = '#pragma once\n#include "engine.h"\n'
            if inc.endswith(".generated.h"):
                cls = re.search(r"UCLASS\([^\n]*\nclass \w+_API (\w+) : public (\w+)", text)
                body = "#undef GENERATED_BODY\n#define GENERATED_BODY()"
                if cls:
                    body += (" public: typedef %s Super; static UClass* StaticClass() { static UClass C; return &C; } private:"
                             % cls.group(2))
                body += "\n"
            path = out / inc
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
