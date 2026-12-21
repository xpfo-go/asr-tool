#pragma once

#include <string>

struct TranscriptionResult;

struct LiveReviewResult {
    std::string text;
    bool reliable = false;
    std::string reason;
    bool allow_broad_correction = false;
    bool allow_partial_review = false;
    bool allow_contraction_repair = false;
};

LiveReviewResult assess_live_review(const TranscriptionResult& result);
