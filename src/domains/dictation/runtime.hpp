#pragma once

#include "src/domains/transcription/inference.hpp"

#include <algorithm>
#include <tuple>

namespace asr::inference {

enum class LiveProfile { Dictation, Bilingual, English, XAsr };

struct LivePlan {
    LiveProfile profile;
    const char* reason;
    const char* resources() const {
        switch (profile) {
            case LiveProfile::Dictation: return "dictation";
            case LiveProfile::Bilingual: return "bilingual";
            case LiveProfile::English: return "english";
            case LiveProfile::XAsr: return "x-asr";
        }
        throw std::invalid_argument("Unknown live profile");
    }
    bool qwen() const { return profile == LiveProfile::English || profile == LiveProfile::Bilingual; }
};

struct LiveEvidence {
    LiveProfile profile;
    unsigned peak_mib;
    unsigned errors;
    unsigned final_p95_ms;
    bool available;
    bool acoustic_hotwords;
};

constexpr unsigned live_margin_mib = 256;
constexpr unsigned default_peak_mib = 1492;

// Only compare profiles measured on the same inputs. Caller provides trusted
// observations, never model claims, CLI-supplied scores or reference text.
inline LivePlan select_live(const Hardware& hw, const std::vector<LiveEvidence>& profiles,
                            bool needs_hotwords, unsigned latency_budget_ms = 2000) {
    const LiveEvidence* best = nullptr;
    const bool pressured = hw.pressure == "warning" || hw.pressure == "critical";
    const auto rank = [=](const LiveEvidence& p) {
        return std::make_tuple(pressured ? p.peak_mib : 0u,
                               p.final_p95_ms > latency_budget_ms, p.errors, p.final_p95_ms, p.peak_mib);
    };
    for (const auto& p : profiles) {
        if (!p.available || !p.peak_mib || !p.final_p95_ms || (needs_hotwords && !p.acoustic_hotwords)) continue;
        // Keep a margin above observed process RSS. Metal shares system memory.
        const uint64_t required = (uint64_t(p.peak_mib) + live_margin_mib) * 1024 * 1024;
        if (hw.available_bytes && *hw.available_bytes < required) continue;
        if (!best || rank(p) < rank(*best)) best = &p;
    }
    if (!best) throw std::runtime_error("No compatible live profile fits the available memory");
    return {best->profile, needs_hotwords ? "acoustic_hotwords" : pressured ? "memory_pressure" :
            best->final_p95_ms > latency_budget_ms ? "best_effort_latency" : "measured_quality"};
}

// Only promote hardware rows backed by same-input live replay measurements.
// ASCEND spk12/spk20 ses1, 653 characters. See experiments/26-stable-delivery.
struct MixedCalibration {
    Backend backend;
    std::string_view chip;
    unsigned threads;
    uint64_t memory_bytes;
    LiveEvidence dictation;
    LiveEvidence x_asr;
};

inline const MixedCalibration* mixed_calibration(const Hardware& hw) {
    static constexpr MixedCalibration rows[] = {
        {Backend::Metal, "Apple M2 Pro", 10, 16ULL << 30,
         {LiveProfile::Dictation, default_peak_mib, 209, 11354, true, true},
         {LiveProfile::XAsr, 663, 94, 9881, true, false}},
    };
    for (const auto& row : rows) {
        if (hw.threads != row.threads || hw.memory_bytes != row.memory_bytes) continue;
        for (const auto& device : hw.devices)
            if (device.ready && device.backend == row.backend && device.name == row.chip) return &row;
    }
    return nullptr;
}

inline LivePlan select_mixed_dictation(const Hardware& hw, bool hotwords, bool x_asr_available) {
    const auto* row = mixed_calibration(hw);
    if (!row) {
        // Keep the default and its minimum start budget without extrapolating quality or speed.
        constexpr uint64_t default_start_bytes = (uint64_t(default_peak_mib) + live_margin_mib) << 20;
        if (hw.available_bytes && *hw.available_bytes < default_start_bytes)
            throw std::runtime_error("Insufficient memory for default dictation on uncalibrated hardware");
        return {LiveProfile::Dictation, "uncalibrated_hardware"};
    }
    auto stream = row->x_asr;
    stream.available = x_asr_available;
    return select_live(hw, {row->dictation, stream}, hotwords);
}

}  // namespace asr::inference
