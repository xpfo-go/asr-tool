"""Check CLI stop behavior with a deliberately slow audio reviewer.

Usage: python3 tests/live_cli_review_deadline.py BUILD_DIR MODEL_DIR MODE
MODE is cooperative or uncooperative.
Requires an arm64 macOS Unix Makefiles build with an up-to-date asr_tool target
and its linker inputs.
"""

import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import threading
import time


def main(build, models, mode):
    if mode not in ("cooperative", "uncooperative"):
        raise ValueError("Expected cooperative or uncooperative mode")
    root = Path(__file__).resolve().parents[1]
    build, models = Path(build).resolve(), Path(models).resolve()
    with tempfile.TemporaryDirectory(prefix="asr-live-deadline-test-") as temporary:
        work = Path(temporary)
        capture = work / "capture.o"
        binary = work / "asr-tool"
        compile_args = ["/usr/bin/c++", "-O3", "-std=gnu++17", "-arch", "arm64",
                        "-I", str(root / "include"), "-c"]
        subprocess.run(compile_args + [str(root / "tests/live_capture_stop.cpp"), "-o", str(capture)],
                       check=True)
        link = shlex.split((build / "CMakeFiles/asr_tool.dir/link.txt").read_text())
        link[link.index("CMakeFiles/asr_tool.dir/src/live_capture.mm.o")] = str(capture)
        if mode == "uncooperative":
            source = (root / "src/live.cpp").read_text()
            call = "result = reviewer_(task.audio);"
            assert source.count(call) == 1
            source = source.replace(call, "std::this_thread::sleep_for(std::chrono::seconds(6));\n                " + call)
            instrumented = work / "live.cpp"
            instrumented.write_text(source)
            live = work / "live.o"
            subprocess.run(compile_args + [str(instrumented), "-o", str(live)], check=True)
            link[link.index("CMakeFiles/asr_tool.dir/src/live.cpp.o")] = str(live)
        else:
            source_path = root / "src/transcriber.cpp"
            source = source_path.read_text()
            call = "return transcribe_samples_impl(samples, samples, false, cancelled);"
            assert source.count(call) == 1
            delay = ("for (int i = 0; i < 300; ++i) {\n"
                     "        std::this_thread::sleep_for(std::chrono::milliseconds(20));\n"
                     "        check_cancelled(cancelled);\n"
                     "    }\n    ")
            instrumented = work / "transcriber.cpp"
            instrumented.write_text("#include <thread>\n#include <chrono>\n" + source.replace(call, delay + call))
            commands = json.loads((build / "compile_commands.json").read_text())
            entry = next(item for item in commands if item["file"] == str(source_path)
                         and "asr_tool.dir" in item["command"])
            compile_transcriber = shlex.split(entry["command"])
            compile_transcriber.insert(1, "-I" + str(root / "src"))
            compile_transcriber[compile_transcriber.index(str(source_path))] = str(instrumented)
            transcriber = work / "transcriber.o"
            compile_transcriber[compile_transcriber.index("-o") + 1] = str(transcriber)
            subprocess.run(compile_transcriber, cwd=build, check=True)
            link[link.index("CMakeFiles/asr_tool.dir/src/transcriber.cpp.o")] = str(transcriber)
        link[link.index("-o") + 1] = str(binary)
        subprocess.run(link, cwd=build, check=True)

        command = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                   str(binary), "--live", "-m", str(models)]
        stopped = threading.Event()
        stop_time = []
        diagnostics = []
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, bufsize=1) as process:
            def read_diagnostics():
                for line in process.stderr:
                    diagnostics.append(line)
                    if line.strip() == "ASR_TEST_STOP":
                        stop_time.append(time.monotonic())
                        stopped.set()

            reader = threading.Thread(target=read_diagnostics)
            reader.start()
            events = []
            end_time = None
            for line in process.stdout:
                event = json.loads(line)
                events.append(event)
                if event["type"] == "run_end":
                    end_time = time.monotonic()
            process.wait(timeout=30)
            exit_time = time.monotonic()
            reader.join(timeout=5)
            assert process.returncode == 0, "".join(diagnostics)
        assert stopped.is_set() and end_time is not None, events
        finals = [event for event in events if event["type"] == "final"]
        assert len(finals) == 1 and finals[0]["reason"] == "review_deadline", events
        assert events[-1]["type"] == "run_end" and events[-1]["status"] == "completed", events
        assert end_time - stop_time[0] < 2.5, (end_time - stop_time[0], events)
        if mode == "cooperative":
            assert exit_time - stop_time[0] < 2.5, exit_time - stop_time[0]
        print(json.dumps({"mode": mode, "stop_to_run_end_seconds": end_time - stop_time[0],
                          "stop_to_exit_seconds": exit_time - stop_time[0], "finals": len(finals)}))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
