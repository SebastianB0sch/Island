"""The harness itself: a cache that hands out an old build, or a runner that says OK about a test it never ran, would make
every other check worthless."""

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cxx  # noqa: E402


@cxx.needs_compiler("that the build cache notices a change")
class BuildCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "inc").mkdir()
        self.header, self.source = self.dir / "inc" / "n.h", self.dir / "a.cpp"
        self.header.write_text("#define N 1\n")
        self.source.write_text('#include "n.h"\n#include <cstdio>\nint main() { std::printf("%d", N); }\n')
        self.use(str(self.dir / "cache"))

    def use(self, cache):
        patch = mock.patch.dict(os.environ, {"DAI_TEST_CACHE": cache})
        patch.start()
        self.addCleanup(patch.stop)

    def build(self, opt="O0"):
        """(what the program prints or None, whether the compiler ran)."""
        exe = self.dir / "a.exe"
        exe.unlink(missing_ok=True)
        with mock.patch.object(cxx.subprocess, "run", wraps=subprocess.run) as run:
            made = cxx.build(self.source, exe, [self.dir / "inc"], opt=opt)
        out = None if made.returncode else subprocess.run([str(exe)], capture_output=True, text=True).stdout
        return out, run.called

    @unittest.skipIf(cxx.compiler() == "cl", "cl builds are not cached")
    def test_only_a_change_builds_again(self):
        self.assertEqual(self.build(), ("1", True))
        self.assertEqual(self.build(), ("1", False))
        self.header.write_text("#define N 2\n")
        self.assertEqual(self.build(), ("2", True), "an edited header")
        self.source.write_text(self.source.read_text().replace("N)", "N + 5)"))
        self.assertEqual(self.build(), ("7", True), "an edited source")
        self.assertEqual(self.build("O1"), ("7", True), "other flags")
        self.assertEqual(self.build(), ("7", False))
        (self.dir / "n.h").write_text("#define N 40\n")                       # found before the one in inc/
        self.assertEqual(self.build(), ("45", True), "a new header that hides the old one")

    def test_a_failed_build_is_not_remembered(self):
        self.header.write_text("#define N nonsense\n")
        self.assertEqual(self.build(), (None, True))
        self.assertEqual(self.build(), (None, True))
        self.header.write_text("#define N 3\n")
        self.assertEqual(self.build(), ("3", True))

    def test_the_cache_can_be_switched_off(self):
        self.use("off")
        self.assertIsNone(cxx.cache_dir("cxx"))
        self.assertEqual([self.build(), self.build()], [("1", True)] * 2)
        self.assertFalse((self.dir / "cache").exists())

    def test_a_library_follows_its_headers_and_reports_errors(self):
        import ctypes
        (self.dir / "k.h").write_text("#define K 4\n")
        lib = self.dir / "k.cpp"
        lib.write_text('#include "k.h"\n#ifdef _WIN32\n__declspec(dllexport)\n#endif\nextern "C" int k() { return K; }\n')
        first = cxx.build_library(lib)
        self.assertEqual((ctypes.CDLL(str(first)).k(), cxx.build_library(lib)), (4, first))
        (self.dir / "k.h").write_text("#define K 5\n")
        second = cxx.build_library(lib)
        self.assertEqual(ctypes.CDLL(str(second)).k(), 5)
        (self.dir / "k.h").write_text("#define K nonsense\n")
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "nonsense"):
                cxx.build_library(lib)

    def test_a_full_cache_drops_what_was_used_longest_ago(self):
        for age, name in enumerate("abcd"):
            (self.dir / name).write_bytes(b"x" * 10)
            os.utime(self.dir / name, (1_700_000_000 - age, 1_700_000_000 - age))
        (self.dir / "new").write_bytes(b"x" * 100)
        cxx.trim([self.dir / n for n in ("c", "a", "d", "b", "gone")], 25)
        self.assertEqual([n for n in "abcd" if (self.dir / n).exists()], ["a", "b"])
        cxx.trim([self.dir / "new"], 0)
        self.assertTrue((self.dir / "new").exists(), "a parallel run may be reading it")

    def test_a_half_written_file_is_never_published(self):
        path = self.dir / "x.json"

        def fail(tmp):
            Path(tmp).write_text("half")
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            cxx.publish(path, fail)
        self.assertEqual([p.name for p in self.dir.glob("x.json*")], [])


class RunnerTests(unittest.TestCase):
    """run.py on a directory of its own with small test files."""

    GOOD = "class GoodTests(unittest.TestCase):\n    def test_a(self):\n        pass\n"

    def run_on(self, *words, **files):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                Path(tmp, f"test_{name}.py").write_text("import os, unittest\n" + textwrap.dedent(text), encoding="utf-8")
            # (the jobs are new processes, which find the files by PYTHONPATH and run.py by its name)
            script = ("import sys; from pathlib import Path; import run\n"
                      "if __name__ == '__main__':\n"
                      "    run.HERE, run.CHECKS = Path(sys.argv[1]), {}\n"
                      "    raise SystemExit(run.main(['-j', '2', *sys.argv[2:]]))\n")
            Path(tmp, "go.py").write_text(script, encoding="utf-8")
            done = subprocess.run([sys.executable, str(Path(tmp, "go.py")), tmp, *words], capture_output=True, text=True, timeout=60,
                                  env={**os.environ, "PYTHONPATH": os.pathsep.join([tmp, str(HERE)]), "DAI_TEST_CACHE": "off"})
        return done.returncode, done.stdout + done.stderr

    def test_a_good_file_passes(self):
        status, text = self.run_on(good=self.GOOD)
        self.assertEqual(status, 0, text)
        self.assertIn("OK: 1 tests in 1 jobs", text)

    def test_a_failing_test_and_an_error(self):
        for body in ("self.fail('planted')", "raise OSError('planted')", "raise SystemExit('planted')"):
            status, text = self.run_on(good=self.GOOD, bad=f"class BadTests(unittest.TestCase):\n    def test_b(self):\n        {body}\n")
            self.assertEqual(status, 1, text)
            self.assertIn("planted", text)

    def test_a_crash(self):
        status, text = self.run_on(bad="class BadTests(unittest.TestCase):\n    def test_b(self):\n        os._exit(0)\n")
        self.assertNotEqual(status, 0, text)

    def test_a_file_that_cannot_be_imported(self):
        status, text = self.run_on(good=self.GOOD, bad="import no_such_module\n" + self.GOOD)
        self.assertEqual(status, 1, text)
        self.assertIn("no_such_module", text)

    def test_a_class_the_runner_does_not_see(self):
        hidden = self.GOOD + "Late = type('Late', (unittest.TestCase,), {'test_l': lambda self: None})\n"
        status, text = self.run_on(good=hidden)
        self.assertEqual(status, 1, text)
        self.assertIn("2 tests in the file, 1 ran", text)

    def test_words_and_strict(self):
        self.assertEqual(self.run_on("nothing_like_it", good=self.GOOD)[0], 1)
        skipping = "class S(unittest.TestCase):\n    def test_s(self):\n        self.skipTest('no reason')\n"
        self.assertEqual(self.run_on(skip=skipping)[0], 0)
        self.assertEqual(self.run_on("--strict", skip=skipping)[0], 1)


if __name__ == "__main__":
    unittest.main()
