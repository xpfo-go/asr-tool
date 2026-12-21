#pragma once

#include <string>
#include <vector>

struct ScoredToken {
    std::string text;
    double probability = -1.0;
};

bool correction_is_conservative(const std::string& original, const std::string& candidate);
std::string correction_rejection_reason(const std::string& original, const std::string& candidate);
bool correction_is_live_review_safe(const std::string& original, const std::string& candidate,
                                    bool allow_contraction_repair = false);
std::string partial_audio_review(const std::string& original, const std::string& candidate);
bool has_weak_token_span(const std::vector<ScoredToken>& tokens);
bool local_correction_is_supported(const std::vector<ScoredToken>& original,
                                   const std::vector<ScoredToken>& candidate);
