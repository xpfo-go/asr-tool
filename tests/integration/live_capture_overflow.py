"""Exercise the macOS capture queue without opening the microphone.

Usage: python3 tests/integration/live_capture_overflow.py BUILD_DIR X_ASR_HOME SPEECH.wav [...]
Requires arm64 Unix Makefiles, compile_commands.json, asr_tool and asr_desktop_service.
Use 16 kHz mono PCM16 with speech in the first twelve seconds.
"""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import wave


# Replace only device startup. Feed ten seconds before holding back the worker
# to fill the real two-second queue. The extra packet must not evict older PCM.
START = r"""
#include <csignal>
#include <fstream>
bool LiveCapture::start() {
    std::ifstream file(std::getenv("ASR_TEST_PCM"), std::ios::binary);
    std::vector<int16_t> data(192000);
    if (!file.read(reinterpret_cast<char*>(data.data()), data.size()*sizeof(int16_t))) std::abort();
    std::vector<float> pcm;
    for (auto x : data) pcm.push_back(x / 32768.0f);
    for (int i = 0; i < 160000; i += 2560)
        impl_->sink(std::vector<float>(pcm.begin()+i, pcm.begin()+std::min(i+2560, 160000)));
    auto format = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:16000 channels:1];
    impl_->output_format = format;
    impl_->converter = [[AVAudioConverter alloc] initFromFormat:format toFormat:format];
    auto buffer = [[AVAudioPCMBuffer alloc] initWithPCMFormat:format frameCapacity:1600];
    buffer.frameLength = 1600;
    for (int i = 160000; i < 192000; i += 1600) {
        std::copy_n(pcm.data()+i, 1600, buffer.floatChannelData[0]);
        impl_->enqueue(buffer);
    }
    if (impl_->pending_samples != 32000 || failed()) std::abort();
    if (std::getenv("ASR_TEST_OVERFLOW")) impl_->enqueue(buffer);
    impl_->started = true;
    impl_->worker = std::thread(&Impl::consume, impl_.get());
    if (std::getenv("ASR_TEST_CLI")) std::raise(SIGINT);
    return true;
}
"""


def link(build, work):
    source = Path(__file__).resolve().parents[2] / "src/adapters/platform/live_capture.mm"
    code = source.read_text()
    injected = work / source.name
    injected.write_text(code[:code.index("bool LiveCapture::start()")] + START +
                        code[code.index("void LiveCapture::stop()"):])
    entries = json.loads((build / "compile_commands.json").read_text())
    entry = next(e for e in entries if e["file"] == str(source) and "asr_tool.dir" in e["command"])
    compile_cmd = shlex.split(entry["command"])
    compile_cmd[compile_cmd.index(str(source))] = injected
    obj = work / "capture.o"
    compile_cmd[compile_cmd.index("-o") + 1] = obj
    subprocess.run(compile_cmd, cwd=build, check=True)
    for target in ("asr_tool", "asr_desktop_service"):
        base = Path(f"CMakeFiles/{target}.dir")
        cmd = shlex.split((build / base / "link.txt").read_text())
        cmd[cmd.index(str(base / "src/adapters/platform/live_capture.mm.o"))] = obj
        cmd[cmd.index("-o") + 1] = work / target
        subprocess.run(cmd, cwd=build, check=True)


def check(work, models, audio):
    with wave.open(str(audio), "rb") as wav:
        assert wav.getparams()[:3] == (1, 2, 16000) and wav.getnframes() >= 192000
        (work / "input.pcm").write_bytes(wav.readframes(192000))
    baseline = None
    for cli in (True, False):
        for overflow in (False, True):
            env = dict(os.environ, ASR_X_ASR_HOME=str(models), HOME=str(work),
                       ASR_TEST_PCM=str(work / "input.pcm"))
            env.pop("ASR_TEST_OVERFLOW", None)
            env.pop("ASR_TEST_CLI", None)
            if overflow:
                env["ASR_TEST_OVERFLOW"] = "1"
            if cli:
                env["ASR_TEST_CLI"] = "1"
            args = [work / "asr_tool", "--live"] if cli else [work / "asr_desktop_service"]
            proc = subprocess.run(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                                   *args, "--x-asr"], env=env, text=True, input="START\nQUIT\n",
                                  capture_output=True, timeout=60)
            assert proc.returncode == ((4 if cli else 1) if overflow else 0), proc.stderr
            events = [json.loads(line) for line in proc.stdout.splitlines()]
            finals = [(e["utterance_id"], e["text"], e["start"], e["end"])
                      for e in events if e["type"] == "final"]
            end = events[-1]
            print(audio.parent.name if audio.name == "audio.wav" else audio.stem,
                args[0].name, "overflow" if overflow else "normal",
                  end, "finals", len(finals), "characters", sum(len(e[1]) for e in finals), flush=True)
            if cli:
                assert end["status"] == ("failed" if overflow else "completed")
                assert end["received_samples"] == 192000 and end["pending_review_samples"] == 0
                if overflow:
                    assert end["error"] == "capture_failed"
            else:
                assert end["type"] == ("error" if overflow else "run_end")
                assert sum(e["type"] == "run_end" for e in events) == int(not overflow)
                stopped = [e for e in events if e["type"] == "capture_stopped"]
                assert len(stopped) == 1
                assert stopped[0].get("reason") == ("capture_failed" if overflow else None)
                if overflow:
                    assert end["reason"] == "capture_failed"
                    assert any(e["type"] == "final" for e in events[events.index(stopped[0])+1:])
            assert any(e[1] for e in finals) and len({e[0] for e in finals}) == len(finals)
            if baseline is None:
                baseline = finals
            assert finals == baseline, (finals, baseline)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    build, models, *files = [Path(x).resolve() for x in sys.argv[1:]]
    with tempfile.TemporaryDirectory(prefix="asr-overflow-") as tmp:
        link(build, Path(tmp))
        for audio in files:
            check(Path(tmp), models, audio)
