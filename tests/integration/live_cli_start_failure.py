"""Check CLI JSONL when a substituted macOS capture device cannot start.

Usage: python3 tests/integration/live_cli_start_failure.py BUILD_DIR MODEL_DIR
Requires an arm64 macOS Unix Makefiles build with an up-to-date asr_tool target
and its linker inputs.
"""

import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


def main(build, models):
    root = Path(__file__).resolve().parents[2]
    build, models = Path(build).resolve(), Path(models).resolve()
    with tempfile.TemporaryDirectory(prefix="asr-live-start-test-") as temporary:
        work = Path(temporary)
        capture = work / "capture.o"
        binary = work / "asr-tool"
        subprocess.run(["/usr/bin/c++", "-O3", "-std=gnu++17", "-arch", "arm64",
                        "-I", str(root), "-c",
                        str(root / "tests/fixtures/live_capture_start_failure.cpp"), "-o", str(capture)],
                       check=True)
        link = shlex.split((build / "CMakeFiles/asr_tool.dir/link.txt").read_text())
        link[link.index("CMakeFiles/asr_tool.dir/src/adapters/platform/live_capture.mm.o")] = str(capture)
        link[link.index("-o") + 1] = str(binary)
        subprocess.run(link, cwd=build, check=True)

        command = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                   str(binary), "--live", "-m", str(models)]
        output_file = work / "live.jsonl"
        for file_output in (False, True):
            invocation = command + (["-o", str(output_file)] if file_output else [])
            result = subprocess.run(invocation, capture_output=True, text=True, timeout=90)
            assert result.returncode == 4, result.stderr
            assert "injected capture start failure" in result.stderr, result.stderr
            if file_output:
                assert not result.stdout, result.stdout
                output = output_file.read_text()
            else:
                output = result.stdout
            events = [json.loads(line) for line in output.splitlines()]
            assert len(events) == 2, events
            assert events[0]["type"] == "run_start", events
            assert events[1] == {"type": "run_end", "received_samples": 0,
                                 "pending_review_samples": 0, "utterance_count": 0, "status": "failed",
                                 "error": "capture_failed"}, events
    print("capture start failure reports run_end on stdout and file output")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
