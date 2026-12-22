"""Check X-ASR CLI/desktop parity with real local weights, without microphone access.

Usage: python3 tests/integration/live_cli_x_asr.py BUILD_DIR X_ASR_HOME SPEECH.wav [...]
Requires current macOS arm64 Makefiles targets asr_tool and asr_desktop_service.
Use 16 kHz mono PCM16 WAVs. Only the test executable replaces live capture.
"""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import wave


def link_cli(build, work):
    source = work / "capture.cpp"
    source.write_text("""
#include "src/adapters/media/audio.hpp"
#include "src/adapters/platform/live_capture.hpp"
#include <algorithm>
#include <csignal>
#include <cstdlib>
#include <utility>

struct LiveCapture::Impl { Sink sink; };
LiveCapture::LiveCapture(Sink sink, LiveCaptureConfig)
    : impl_(std::make_unique<Impl>(Impl{std::move(sink)})) {}
LiveCapture::~LiveCapture() = default;
bool LiveCapture::start() {
    const auto pcm = AudioReader(std::getenv("ASR_TEST_AUDIO")).read_all();
    for (size_t i = 0; i < pcm.size(); i += 2560) {
        impl_->sink(std::vector<float>(pcm.begin() + i, pcm.begin() + std::min(i + 2560, pcm.size())));
    }
    std::raise(SIGINT);
    return true;
}
void LiveCapture::stop() {}
bool LiveCapture::failed() const { return false; }
bool LiveCapture::sink_failed() const { return false; }
std::string LiveCapture::error_message() const { return {}; }
""")
    root = Path(__file__).resolve().parents[2]
    obj = work / "capture.o"
    subprocess.run(["/usr/bin/c++", "-O3", "-std=gnu++17", "-arch", "arm64", "-I",
                    root, "-c", source, "-o", obj], check=True)
    link = shlex.split((build / "CMakeFiles/asr_tool.dir/link.txt").read_text())
    link[link.index("CMakeFiles/asr_tool.dir/src/adapters/platform/live_capture.mm.o")] = obj
    binary = work / "asr-tool"
    link[link.index("-o") + 1] = binary
    subprocess.run(link, cwd=build, check=True)
    return binary


def replay(build, cli, env, audio, output, sentences):
    with wave.open(str(audio), "rb") as wav:
        assert wav.getparams()[:3] == (1, 2, 16000)
        samples = wav.getnframes()
    sandbox = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
    options = ["--x-asr"] + (["--sentence-endpoints"] if sentences else [])
    args = sandbox + [cli, "--live", *options, "-o", output]
    result = subprocess.run(args, env=dict(env, ASR_TEST_AUDIO=str(audio)), text=True,
                            capture_output=True, timeout=180)
    assert result.returncode == 0 and not result.stdout, result.stderr
    events = list(map(json.loads, output.read_text().splitlines()))
    assert events[0]["type"] == "run_start"
    assert events[0]["sentence_endpoints"] is sentences
    assert events[0]["stream_model"] == "x-asr-480ms-zh-en-punct-int8-2026-06-05"
    assert events[-1] == dict(type="run_end", status="completed", received_samples=samples,
                              pending_review_samples=0, utterance_count=sum(e["type"] == "final" for e in events))
    assert all(e["type"] in ("provisional", "final") for e in events[1:-1])
    args = sandbox + [build / "asr_desktop_service", *options, "--replay", audio]
    with subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as helper:
        try:
            ready = json.loads(helper.stdout.readline())
            assert ready["type"] == "ready" and ready["profile"] == "x-asr"
            assert ready["sentence_endpoints"] is sentences
            print("START", file=helper.stdin, flush=True)
            desktop = []
            for line in helper.stdout:
                desktop.append(json.loads(line))
                if desktop[-1]["type"] == "run_end":
                    break
            assert desktop[0] == dict(ready, type="run_start")
            assert desktop[-1]["type"] == "run_end"
            print("QUIT", file=helper.stdin, flush=True)
            assert helper.wait(timeout=10) == 0
        finally:
            if helper.poll() is None:
                helper.kill()

    # Final delivery is asynchronous. Compare each stream in order without wall clocks.
    def payload(records, kind):
        return [{k: v for k, v in e.items() if k not in ("emitted_seconds", "received_samples")}
                for e in records if e["type"] == kind]

    for kind in ("provisional", "final"):
        assert payload(events, kind) == payload(desktop, kind), (audio, kind)
    finals = payload(events, "final")
    assert desktop[-1]["utterance_count"] == len(finals)
    assert sorted(r["utterance_id"] for r in finals) == list(range(1, len(finals) + 1))
    assert any(e["text"] for e in finals)
    assert all(not e["reviewed"] and e["reason"] == "streaming_final" for e in finals)
    print(audio, samples, len(finals), "finals matched", options)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    build, models, *files = map(Path.resolve, map(Path, sys.argv[1:]))
    with tempfile.TemporaryDirectory(prefix="asr-x-asr-") as tmp:
        work = Path(tmp)
        cli = link_cli(build, work)
        env = dict(os.environ, ASR_X_ASR_HOME=str(models), HOME=tmp)
        for i, audio in enumerate(files):
            for sentences in (False, True):
                replay(build, cli, env, audio, work / f"{i}-{sentences}.jsonl", sentences)
