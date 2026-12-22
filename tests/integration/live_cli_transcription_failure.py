"""Exercise a streaming failure delivered through the live capture callback.

Usage: python3 tests/integration/live_cli_transcription_failure.py BUILD_DIR MODEL_DIR
Requires an arm64 macOS Unix Makefiles build with an up-to-date asr_tool target.
"""

import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


def _build_failing_transcriber(root, work, build):
    capture_source = work / "capture.cpp"
    capture_source.write_text('''
#include "src/adapters/platform/live_capture.hpp"
#include <exception>
#include <utility>
struct LiveCapture::Impl { Sink sink; std::string error; };
LiveCapture::LiveCapture(Sink sink, LiveCaptureConfig)
    : impl_(std::make_unique<Impl>(Impl{std::move(sink), {}})) {}
LiveCapture::~LiveCapture() = default;
bool LiveCapture::start() {
    try { impl_->sink(std::vector<float>(16000, 0.0f)); }
    catch (const std::exception& error) { impl_->error = error.what(); }
    return true;
}
void LiveCapture::stop() {}
bool LiveCapture::failed() const { return !impl_->error.empty(); }
bool LiveCapture::sink_failed() const { return !impl_->error.empty(); }
std::string LiveCapture::error_message() const { return impl_->error; }
''')
    capture = work / "capture.o"
    subprocess.run(["/usr/bin/c++", "-O3", "-std=gnu++17", "-arch", "arm64",
                    "-I", str(root), "-c", str(capture_source),
                    "-o", str(capture)], check=True)
    source_path = root / "src/adapters/recognition/zipformer/streaming.cpp"
    source = source_path.read_text()
    marker = "void StreamingTranscriber::push(const float* samples, size_t count) {"
    assert source.count(marker) == 1
    instrumented = work / "streaming.cpp"
    instrumented.write_text(source.replace(marker, marker +
        '\n    throw std::runtime_error("injected streaming failure");'))
    commands = json.loads((build / "compile_commands.json").read_text())
    entry = next(item for item in commands if item["file"] == str(source_path)
                 and "asr_tool.dir" in item["command"])
    compile_command = shlex.split(entry["command"])
    compile_command[compile_command.index(str(source_path))] = str(instrumented)
    streaming = work / "streaming.o"
    compile_command[compile_command.index("-o") + 1] = str(streaming)
    subprocess.run(compile_command, cwd=build, check=True)
    link = shlex.split((build / "CMakeFiles/asr_tool.dir/link.txt").read_text())
    link[link.index("CMakeFiles/asr_tool.dir/src/adapters/platform/live_capture.mm.o")] = str(capture)
    link[link.index("CMakeFiles/asr_tool.dir/src/adapters/recognition/zipformer/streaming.cpp.o")] = str(streaming)
    binary = work / "asr-tool"
    link[link.index("-o") + 1] = str(binary)
    subprocess.run(link, cwd=build, check=True)
    return binary


def main(build, models):
    root = Path(__file__).resolve().parents[2]
    build, models = Path(build).resolve(), Path(models).resolve()
    with tempfile.TemporaryDirectory(prefix="asr-live-stream-failure-") as temporary:
        work = Path(temporary)
        binary = _build_failing_transcriber(root, work, build)
        command = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                   str(binary), "--live", "-m", str(models)]
        output_file = work / "live.jsonl"
        for file_output in (False, True):
            invocation = command + (["-o", str(output_file)] if file_output else [])
            result = subprocess.run(invocation, capture_output=True, text=True, timeout=90)
            assert result.returncode == 4, result.stderr
            assert "injected streaming failure" in result.stderr, result.stderr
            if file_output:
                assert not result.stdout, result.stdout
                output = output_file.read_text()
            else:
                output = result.stdout
            events = [json.loads(line) for line in output.splitlines()]
            assert [event["type"] for event in events] == ["run_start", "run_end"], events
            assert events[-1]["status"] == "failed", events
            assert events[-1]["error"] == "transcription_failed", events
    print("streaming callback failure reports transcription_failed on stdout and file output")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
