#include "src/domains/dictation/live_review.hpp"
#include "src/contracts/native/types.hpp"

LiveReviewResult assess_live_review(const TranscriptionResult& result) {
    if (!result.success) return {};
    bool reliable = true;
    bool broad = true;
    for (const auto& segment : result.segments) {
        if (!segment.confidence) return {result.full_text, false, "confidence_unavailable"};
        for (const auto& reason : segment.review_reasons) {
            if (reason == "low_asr_confidence" || reason == "repetition") reliable = false;
        }
        broad = broad && *segment.confidence >= 0.65;
    }
    return {result.full_text, reliable, reliable ? "" : "low_asr_confidence", reliable && broad};
}
