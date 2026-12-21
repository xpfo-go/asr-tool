"""Inject a capture failure while the desktop service drains on STOP.

Usage: python3 tests/integration/desktop_capture_stop_failure.py BUILD_DIR MODEL_DIR
Requires an arm64 macOS Unix Makefiles build of asr_desktop_service.
"""

import json
from pathlib import Path
import selectors
import shlex
import subprocess
import sys
import tempfile


def main(build, models):
    root = Path(__file__).resolve().parents[2]
    build, models = Path(build).resolve(), Path(models).resolve()
    with tempfile.TemporaryDirectory(prefix="asr-desktop-stop-failure-") as temporary:
        work = Path(temporary)
        source = work / "capture.cpp"
        source.write_text('''
#include "src/adapters/platform/live_capture.hpp"
#include <utility>
struct LiveCapture::Impl { bool failure = false; };
LiveCapture::LiveCapture(Sink, LiveCaptureConfig) : impl_(std::make_unique<Impl>()) {}
LiveCapture::~LiveCapture() = default;
bool LiveCapture::start() { return true; }
void LiveCapture::stop_input() {}
void LiveCapture::stop() { impl_->failure = true; }
bool LiveCapture::failed() const { return impl_->failure; }
bool LiveCapture::sink_failed() const { return impl_->failure; }
std::string LiveCapture::error_message() const { return "injected drain failure"; }
''')
        capture = work / "capture.o"
        subprocess.run(["/usr/bin/c++", "-O3", "-std=gnu++17", "-arch", "arm64",
                        "-I", str(root), "-c", str(source), "-o", str(capture)],
                       check=True)
        link = shlex.split((build / "CMakeFiles/asr_desktop_service.dir/link.txt").read_text())
        link[link.index("CMakeFiles/asr_desktop_service.dir/src/adapters/platform/live_capture.mm.o")] = str(capture)
        binary = work / "asr_desktop_service"
        link[link.index("-o") + 1] = str(binary)
        subprocess.run(link, cwd=build, check=True)
        command = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                   str(binary), "-m", str(models)]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, bufsize=0) as process:
            selector = selectors.DefaultSelector()
            selector.register(process.stdout, selectors.EVENT_READ)
            events = []

            def read_event():
                if not selector.select(60):
                    process.kill()
                    raise AssertionError("desktop service did not emit an event")
                line = process.stdout.readline()
                assert line, "desktop service exited before emitting an event"
                event = json.loads(line)
                events.append(event)
                return event["type"]

            assert read_event() == "ready", events
            process.stdin.write(b"START\n")
            assert read_event() == "run_start", events
            process.stdin.write(b"STOP\n")
            assert read_event() == "capture_stopped", events
            assert read_event() == "error", events
            assert process.wait(timeout=10) == 1, events
            assert b"injected drain failure" in process.stderr.read()
            assert all(event["type"] != "run_end" for event in events), events
    print("desktop drain failure reports error instead of completion")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
