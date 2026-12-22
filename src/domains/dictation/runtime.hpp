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
        const uint64_t required = (uint64_t(p.peak_mib) + 256) * 1024 * 1024;
        if (hw.available_bytes && *hw.available_bytes < required) continue;
        if (!best || rank(p) < rank(*best)) best = &p;
    }
    if (!best) throw std::runtime_error("No compatible live profile fits the available memory");
    return {best->profile, needs_hotwords ? "acoustic_hotwords" : pressured ? "memory_pressure" :
            best->final_p95_ms > latency_budget_ms ? "best_effort_latency" : "measured_quality"};
}

// ASCEND spk12/spk20 ses1, 653 reference characters. Worst per-recording
// final P95 and peak sampled process tree, see experiments/26-stable-delivery.
inline LivePlan select_mixed_dictation(const Hardware& hw, bool hotwords, bool x_asr_available) {
    return select_live(hw, {{LiveProfile::Dictation, 1492, 209, 11354, true, true},
                            {LiveProfile::XAsr, 663, 94, 9881, x_asr_available, false}}, hotwords);
}

}  // namespace asr::inference
