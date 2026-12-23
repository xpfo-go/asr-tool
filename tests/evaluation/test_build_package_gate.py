import os
import shutil
import sys
from pathlib import Path
import subprocess
import tempfile
import unittest


REPOSITORY = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = REPOSITORY / "tools/build" / "build-macos-app.sh"


class BuildPackageGateTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.build = self.root / "build"
        self.ctest_marker = self.root / "ctest-called"

        cmake = self.bin / "cmake"
        cmake.write_bytes(b"#!/bin/sh\nexit 0\n")
        cmake.chmod(0o700)

        ctest = self.bin / "ctest"
        ctest.write_text(
            "#!/bin/sh\n"
            "case \" $* \" in\n"
            "  *' --show-only=json-v1 '*)\n"
            "    python3 -c 'import json,os; "
            "print(json.dumps({\"tests\":[{}]*int(os.environ[\"FIXTURE_TEST_COUNT\"])}))'\n"
            "    exit 0\n"
            "    ;;\n"
            "esac\n"
            "printf '%s\\n' called > \"$FIXTURE_CTEST_MARKER\"\n"
            "exit \"$FIXTURE_CTEST_EXIT\"\n", newline="\n"
        )
        ctest.chmod(0o700)

    def run_build_script(self, test_count, ctest_exit=42):
        environment = os.environ.copy()
        shell = "bash"
        if os.name == "nt":
            git = Path(shutil.which("git")).resolve()
            shell = next(p for parent in git.parents if (p := parent / "usr/bin/sh.exe").is_file())
            # Git for Windows includes Bash as sh. Supply python3 under the name
            # used by the macOS script, without relying on Windows Store aliases.
            (self.bin / "python3").write_bytes(
                f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n'.encode())
            environment["PATH"] = str(shell.parent) + os.pathsep + environment["PATH"]
        environment.update({
            "PATH": str(self.bin) + os.pathsep + environment["PATH"],
            "ASR_RUN_TESTS": "1",
            "FIXTURE_TEST_COUNT": str(test_count),
            "FIXTURE_CTEST_EXIT": str(ctest_exit),
            "FIXTURE_CTEST_MARKER": self.ctest_marker.as_posix(),
        })
        return subprocess.run(
            [shell, BUILD_SCRIPT.as_posix(), self.build.as_posix()],
            cwd=REPOSITORY,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_zero_registered_tests_fail_before_running_ctest(self):
        result = self.run_build_script(test_count=0)

        self.assertEqual(result.returncode, 1)
        self.assertIn("requires at least one registered CTest test", result.stderr)
        self.assertFalse(self.ctest_marker.exists())

    def test_registered_tests_run_and_preserve_ctest_failure(self):
        result = self.run_build_script(test_count=1, ctest_exit=42)

        self.assertEqual(result.returncode, 42)
        self.assertTrue(self.ctest_marker.exists())


if __name__ == "__main__":
    unittest.main()
