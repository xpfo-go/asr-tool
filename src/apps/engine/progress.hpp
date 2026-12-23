#pragma once

#include "src/contracts/native/messages.hpp"
#include "src/contracts/native/types.hpp"
#include <chrono>
#include <cstdio>

namespace asr::ui {

inline const char* phase_label(TranscriptionPhase phase) {
    switch (phase) {
        case TranscriptionPhase::Preparing: return text("Preparing", "准备");
        case TranscriptionPhase::Transcribing: return text("Transcribing", "转写");
        case TranscriptionPhase::AnalyzingSpeakers: return text("Labeling speakers", "区分说话人");
        case TranscriptionPhase::Reviewing: return text("Reviewing", "复核");
        case TranscriptionPhase::CheckingFacts: return text("Checking facts", "核对事实");
    }
    return "";
}

inline TranscriptionProgressSink console_progress() {
    using Clock = std::chrono::steady_clock;
    return [start = Clock::now(), last = Clock::time_point{}, phase = TranscriptionPhase::Preparing]
           (const TranscriptionProgress& progress) mutable {
        const auto now = Clock::now();
        if (!progress.total || (phase == progress.phase && last != Clock::time_point{} &&
            now - last < std::chrono::seconds(1) && progress.completed != progress.total)) return;
        phase = progress.phase;
        last = now;
        std::fprintf(stderr, "%s  %.0f%%  %.1fs\n", phase_label(phase),
                     100.0 * progress.completed / progress.total, std::chrono::duration<double>(now - start).count());
    };
}

}  // namespace asr::ui
