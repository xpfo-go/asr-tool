#include "src/adapters/recognition/qwen/qwen_live.hpp"

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <unistd.h>

namespace fs = std::filesystem;

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    auto name = (fs::temp_directory_path() / "qwen-live-XXXXXX").string();
    if (!mkdtemp(name.data())) return 2;
    const fs::path root(name);
    struct Cleanup {
        fs::path directory;
        ~Cleanup() { std::error_code ec; fs::remove_all(directory, ec); }
    } cleanup{root};
    if (setenv("ASR_QWEN_LIVE_HOME", root.c_str(), 1)) return 2;
    fs::create_directories(root / "venv/bin");
    fs::create_directories(root / "asr");
    fs::create_symlink(argv[1], root / "venv/bin/python");
    fs::create_directory_symlink(argv[2], root / "asr/adapter");
    // Exercise the real framed protocol without a model or a microphone.
    const auto script = root / "asr/qwen_live.py";
    std::ofstream(script) << R"PY(
import sys, struct, time, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / "adapter"))
from qwen_live import serve

def decode(data):
    value, = struct.unpack("<f", data[:4])
    if value == 1:
        assert len(data) == 320000 * 4
        return "测试"
    if value == 2:
        raise ValueError()
    if value == 3:
        os._exit(1)
    if value == 4:
        sys.stdout.buffer.write(struct.pack("<I", 8193))
        sys.stdout.buffer.flush()
    if value == 5:
        time.sleep(15)
    if value == 6:
        sys.stdout.buffer.write(struct.pack("<I", 1) + b"\xff")
        sys.stdout.buffer.flush()
    return ""
serve(sys.stdin.buffer, sys.stdout.buffer, decode, english=sys.argv[1:] == ["--english"])
Path(__file__).with_suffix(".closed").touch()
)PY";
    {
        QwenLive english(true);
        if (!english.connected()) throw std::runtime_error("Explicit English mode not acknowledged");
    }
    if (!fs::exists(root / "asr/qwen_live.closed"))
        throw std::runtime_error("Idle reviewer did not receive EOF on shutdown");
    for (float signal : {3.f, 4.f, 5.f, 6.f}) {
        QwenLive reviewer;
        if (reviewer.review({2.f}).reliable || !reviewer.connected())
            throw std::runtime_error("Recognition failure must not desynchronize later reviews");
        auto result = reviewer.review(std::vector<float>(LIVE_REVIEW_SAMPLE_LIMIT, 1.f));
        if (result.text != "测试" || !result.reliable || !result.allow_broad_correction ||
            !result.allow_partial_review || !result.allow_contraction_repair)
            throw std::runtime_error("Full endpoint failed");
        result = reviewer.review({signal});
        if (result.reliable || result.reason != "review_failed" || reviewer.connected() ||
            reviewer.review({1.f}).reliable)
            throw std::runtime_error("Worker failure must preserve initial text and retire channel");
    }
    // A worker from before English support can still serve bilingual
    // sessions, but must not report readiness for English dictation.
    std::ofstream(script) << "import sys,struct\n"
        "sys.stdout.buffer.write(struct.pack('<I', 5) + b'ready')\n"
        "sys.stdout.buffer.flush()\nsys.stdin.buffer.read()\n";
    bool refused = false;
    try { QwenLive english(true); }
    catch (const std::runtime_error&) { refused = true; }
    if (!refused) throw std::runtime_error("Legacy worker silently switched English to Chinese");
    { QwenLive compatible; }
    std::ofstream(script) << "print('bad handshake', flush=True)\n";
    try { QwenLive reviewer; }
    catch (const std::runtime_error&) { return 0; }
    throw std::runtime_error("Invalid startup must not announce readiness");
}
