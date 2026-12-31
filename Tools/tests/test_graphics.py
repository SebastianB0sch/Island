"""The graphics levels (DAGraphics.cpp), compiled as they are against a handful of stand-ins: what a level asks of the engine, that
the choice is kept, that a new window size counts. And the renderer's settings in DefaultEngine.ini."""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import cxx

REPO = Path(__file__).resolve().parents[2]
MODULE = REPO / "DuelAcademyIsland" / "Source" / "DuelAcademyIsland"
STUBS = ("CoreMinimal", "DuelAcademyIsland", "Engine/Engine", "Engine/GameViewportClient", "GameFramework/GameUserSettings", "Misc/App",
         "Misc/CommandLine", "Misc/ConfigCacheIni", "Misc/Parse", "UnrealClient")
ENGINE = r"""
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <map>
#include <string>
#include <strings.h>
#include <vector>
#define TEXT(x) x
#define DUELACADEMYISLAND_API
#define UE_LOG(...)
#define GGameUserSettingsIni "user.ini"
typedef char TCHAR; typedef uint8_t uint8; typedef int32_t int32; typedef uint32_t uint32;
enum { INDEX_NONE = -1 };
namespace ESearchCase { enum Type { IgnoreCase }; }
struct FString { std::string S; FString() {} FString(const char* s) : S(s) {} const char* operator*() const { return S.c_str(); }
  bool Equals(const FString& o, ESearchCase::Type) const { return !strcasecmp(S.c_str(), o.S.c_str()); } };
template <class T> struct TArray { std::vector<T> D; TArray(std::initializer_list<T> l) : D(l) {} const T& operator[](int32 i) const { return D[i]; }
  template <class F> int32 IndexOfByPredicate(F f) const { for (size_t i = 0; i < D.size(); i++) if (f(D[i])) return (int32)i; return -1; } };
struct FMath { static float Clamp(float v, float a, float b) { return std::min(std::max(v, a), b); } };
struct FIntPoint { int32 X = 0, Y = 0; };
namespace EWindowMode { enum Type { Fullscreen, WindowedFullscreen, Windowed }; }
struct UGameUserSettings { std::map<std::string, float> Q; int Applied = 0;
#define Q_(n) void Set##n##Quality(int32 v) { Q[#n] = v; }
  Q_(GlobalIllumination) Q_(Reflection) Q_(Shadow) Q_(PostProcessing) Q_(VisualEffect) Q_(Texture) Q_(Foliage) Q_(Shading) Q_(ViewDistance) Q_(AntiAliasing)
  void SetResolutionScaleValueEx(float v) { Q["Percent"] = v; } void ApplyNonResolutionSettings() { Applied++; }
  EWindowMode::Type GetFullscreenMode() { return EWindowMode::WindowedFullscreen; } FIntPoint GetDesktopResolution() { return {3840, 2160}; } FIntPoint GetScreenResolution() { return {1280, 720}; } };
struct FViewport; typedef void (*FResized)(FViewport*, uint32);
struct FResizeEvent { std::vector<FResized> F; void AddStatic(FResized f) { F.push_back(f); } };
struct FViewport { FIntPoint Size; FIntPoint GetSizeXY() const { return Size; } static inline FResizeEvent ViewportResizedEvent; };
struct UGameViewportClient { FViewport* Viewport = nullptr; };
struct UEngine { UGameViewportClient* GameViewport = nullptr; UGameUserSettings Settings; UGameUserSettings* GetGameUserSettings() { return &Settings; } };
inline UEngine* GEngine = nullptr;
struct FApp { static inline bool bCan = true; static bool CanEverRender() { return bCan; } };
inline bool IsRunningCommandlet() { return false; }
struct FCommandLine { static inline std::string L; static const char* Get() { return L.c_str(); } };
struct FParse { static bool Value(const char* l, const char* k, FString& o) { std::string s(l); auto i = s.find(k); if (i == std::string::npos) return false;
  o = s.substr(i + std::string(k).size()).c_str(); return true; } };
struct FConfigCacheIni { std::map<std::string, std::string> D; void SetString(const char* s, const char* k, const char* v, const char*) { D[std::string(s) + k] = v; }
  bool GetString(const char* s, const char* k, FString& o, const char*) { auto i = D.find(std::string(s) + k); if (i == D.end()) return false; o = i->second.c_str(); return true; } void Flush(bool, const char*) {} };
inline FConfigCacheIni* GConfig = nullptr;
"""
MAIN = r"""
#include "DAGraphics.cpp"
static void Say(const char* What) { auto& S = GEngine->Settings; printf("%s", What); for (auto& p : S.Q) printf(" %s=%g", p.first.c_str(), p.second); printf(" Applied=%d\n", S.Applied); }
int main() {
  UEngine E; GEngine = &E; FConfigCacheIni C; GConfig = &C;
  FApp::bCan = false; DAGraphics::Start(); Say("blind"); FApp::bCan = true;
  DAGraphics::Start(); DAGraphics::Start(); Say("first");
  UGameViewportClient V; FViewport P, Other; P.Size = {1920, 1080}; V.Viewport = &P; E.GameViewport = &V;
  for (auto F : FViewport::ViewportResizedEvent.F) { F(&Other, 0); } Say("other");
  for (auto F : FViewport::ViewportResizedEvent.F) { F(&P, 0); } Say("small");
  P.Size = {3840, 2160};
  for (int i = 0; i < 4; i++) { DAGraphics::Set((EDAGraphics)i); Say(*DAGraphics::Names()[i]); }
  printf("kept=%d\n", (int)DAGraphics::Get()); FCommandLine::L = "-game -DAGraphics=performance"; printf("line=%d\n", (int)DAGraphics::Get());
  FCommandLine::L = "-DAGraphics=nonsense"; printf("nonsense=%d\n", (int)DAGraphics::Get());
}
"""


@unittest.skipIf(cxx.compiler() in (None, "cl"), "no clang or gcc")
class LevelsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for name in STUBS:
                path = tmp / "inc" / f"{name}.h"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('#pragma once\n#include "stand_in.h"\n', encoding="utf-8")
            (tmp / "inc" / "stand_in.h").write_text(ENGINE, encoding="utf-8")
            (tmp / "main.cpp").write_text(MAIN, encoding="utf-8")
            built = cxx.build(tmp / "main.cpp", tmp / "graphics", [tmp / "inc", MODULE / "Public", MODULE / "Private"], ("-w",))
            if built.returncode:
                raise AssertionError(built.stderr)
            text = subprocess.run([str(tmp / "graphics")], capture_output=True, text=True, check=True).stdout
        cls.said = {}
        for line in text.splitlines():
            word, *rest = line.split(" ")
            cls.said[word.split("=")[0]] = {k: float(v) for k, v in (r.split("=") for r in rest)} if rest else float(word.split("=")[1])

    def test_a_new_player_starts_balanced_and_not_at_epic(self):
        first = self.said["first"]
        self.assertEqual({first[k] for k in ("GlobalIllumination", "Reflection", "Shadow", "PostProcessing", "VisualEffect")}, {2.0})
        self.assertEqual({first[k] for k in ("Texture", "Foliage", "Shading", "ViewDistance", "AntiAliasing")}, {3.0})
        self.assertAlmostEqual(first["Percent"], 100 * 1300 / 2160, 1)

    def test_a_server_or_a_script_is_left_alone(self):
        self.assertEqual(self.said["blind"], {"Applied": 0.0})

    def test_a_small_window_is_drawn_whole_and_only_the_games_window_counts(self):
        self.assertEqual(self.said["other"], self.said["first"])
        self.assertEqual(self.said["small"]["Percent"], 100.0)
        self.assertEqual(self.said["small"]["Applied"], self.said["first"]["Applied"] + 1)      # started twice, listening once

    def test_each_level_asks_for_no_less_than_the_one_below(self):
        steps = [self.said[n] for n in ("Performance", "Balanced", "High", "Native")]
        for low, high in zip(steps, steps[1:]):
            self.assertTrue(all(high[k] >= low[k] for k in low), (low, high))
            self.assertNotEqual({k: v for k, v in low.items() if k != "Applied"}, {k: v for k, v in high.items() if k != "Applied"})
        self.assertEqual((steps[0]["Percent"], steps[3]["Percent"]), (50.0, 100.0))

    def test_nothing_in_it_has_a_bare_name(self):
        """Unreal compiles many files as one: a nameless namespace with a "Key" in it hides behind other files' variables, an error there."""
        self.assertNotRegex((MODULE / "Private" / "DAGraphics.cpp").read_text(encoding="utf-8"), r"(?m)^namespace\s*\{")

    def test_the_choice_is_kept_and_the_command_line_goes_first(self):
        self.assertEqual((self.said["kept"], self.said["line"], self.said["nonsense"]), (3.0, 0.0, 1.0))


class BenchTests(unittest.TestCase):
    """Tools/tour/bench.py: from the game's log to the table."""

    def test_a_log_becomes_a_table(self):
        sys.path.insert(0, str(REPO / "Tools" / "tour"))
        try:
            import bench
        finally:
            sys.path.pop(0)
        source = (MODULE / "Private" / "DATourSubsystem.cpp").read_text(encoding="utf-8")
        said = re.search(r'TEXT\("(DATour: %s frame[^"]+)"\)', source).group(1).replace("%d", "%s")
        new = bench.times(["[1]LogDATour: Display: " + said % ("plaza", 8.0, 9.5, 150), "LogDATour: DATour: PASS 1 shots"])
        self.assertEqual(new, {"plaza": [8.0, 9.5]})
        text = bench.table({"Balanced": new}, {"Balanced": {"plaza": [16.0, 20.0]}})
        self.assertIn("8.0 (9.5) -50%", text)
        self.assertRegex(text, r"frames a second\s+125")
        names = re.search(r"All = \{([^}]+)\}", (MODULE / "Private" / "DAGraphics.cpp").read_text(encoding="utf-8")).group(1)
        self.assertEqual(tuple(re.findall(r'"(\w+)"', names)), bench.LEVELS)


class RendererTests(unittest.TestCase):
    def test_every_setting_is_written_once(self):
        text = (REPO / "DuelAcademyIsland" / "Config" / "DefaultEngine.ini").read_text(encoding="utf-8")
        keys = re.findall(r"^(r\.[\w.]+)=", text, re.M)
        self.assertEqual(sorted(keys), sorted(set(keys)))
        part = text.split("[SystemSettings]")[1].split("\n[")[0]
        self.assertIn("r.Shadow.Virtual.NonNanite.IncludeInCoarsePages=0", part)
        self.assertIn("SkyCloudCubeFacePerFrame=2", part)


if __name__ == "__main__":
    unittest.main()
