#include "src/domains/dictation/runtime.hpp"
#include "src/domains/transcription/inference.hpp"
#include <stdexcept>

using namespace asr::inference;

int main() {
    Hardware hw;
    auto rejects = [&](const char* device, uint64_t size = 0) {
        try { select_device(hw, device, size); }
        catch (const std::runtime_error&) { return; }
        throw std::runtime_error("Unexpected device substitution");
    };
    rejects("auto");
    hw.devices.push_back({Backend::CPU, "CPU", 0, true, {}, {}});
    hw.devices.push_back({Backend::CUDA, "failed", 0, false, 128, 128});
    rejects("cuda");
    if (select_device(hw, "auto").reason != "no_usable_accelerator") return 1;
    hw.devices.push_back({Backend::CUDA, "busy", 1, true, 2, 16});
    hw.devices.push_back({Backend::CUDA, "free", 2, true, 8, 16});
    const auto selected = select_device(hw, "auto", 6);
    if (selected.backend != Backend::CUDA || selected.index != 2 || !selected.allow_cpu_retry) return 2;
    if (select_device(hw, "cuda").allow_cpu_retry || select_device(hw, "cpu").backend != Backend::CPU) return 3;
    if (select_device(hw, "auto", 9).reason != "insufficient_device_memory") return 4;
    rejects("cuda", 9);
    rejects("metal");
    hw.devices.push_back({Backend::Metal, "shared", 3, true, {}, {}});
    if (select_device(hw, "metal").index != 3) return 5;
    hw.available_bytes = 2ULL << 30;
    if (select_mixed_dictation(hw, false, true).profile != LiveProfile::Dictation) return 16;
    hw.threads = 10;
    hw.memory_bytes = 16ULL << 30;
    if (mixed_calibration(hw)) return 17;
    hw.devices.back().name = "Apple M2 Pro";
    if (!mixed_calibration(hw)) return 18;
    auto untested = hw;
    untested.memory_bytes = 32ULL << 30;
    if (mixed_calibration(untested)) return 19;
    untested = hw;
    untested.devices.back().ready = false;
    if (mixed_calibration(untested)) return 20;
    untested = hw;
    untested.threads = 12;
    if (std::string_view(select_mixed_dictation(untested, false, true).reason) != "uncalibrated_hardware") return 21;
    untested.available_bytes = (1748ULL << 20) - 1;
    try { select_mixed_dictation(untested, false, true); return 22; }
    catch (const std::runtime_error&) {}
    untested.available_bytes = 1748ULL << 20;
    if (select_mixed_dictation(untested, false, true).profile != LiveProfile::Dictation) return 23;
    untested = hw;
    untested.devices.back().backend = Backend::CoreML;
    if (mixed_calibration(untested)) return 24;
    if (select_mixed_dictation(hw, false, true).profile != LiveProfile::XAsr) return 6;
    if (select_mixed_dictation(hw, true, true).profile != LiveProfile::Dictation) return 7;
    if (select_mixed_dictation(hw, false, false).profile != LiveProfile::Dictation) return 8;
    const std::vector<LiveEvidence> candidates{
        {LiveProfile::Dictation, 1000, 1, 2001, true, true},
        {LiveProfile::Bilingual, 1200, 4, 1500, true, true},
        {LiveProfile::English, 800, 0, 500, false, true}};
    if (select_live(hw, candidates, false).profile != LiveProfile::Bilingual) return 9;
    if (select_live(hw, candidates, false, 2500).profile != LiveProfile::Dictation) return 10;
    hw.pressure = "warning";
    if (select_live(hw, candidates, false).profile != LiveProfile::Dictation) return 11;
    hw.available_bytes = 1ULL << 30;
    try { select_mixed_dictation(hw, true, true); return 12; }
    catch (const std::runtime_error&) {}
    if (select_mixed_dictation(hw, false, true).profile != LiveProfile::XAsr) return 13;
    apply_memory_limit(hw, 2048, 1024);
    if (hw.memory_bytes != 2048 || hw.available_bytes != 1024) return 14;
    rejects("metal", 1025);
    apply_memory_limit(hw, 1024, 2048);
    if (hw.available_bytes != 0) return 15;
}
