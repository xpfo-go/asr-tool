#pragma once

#include "src/domains/transcription/speech_decoder.hpp"

#include <algorithm>
#include <stdexcept>
#include <string>

inline SpeechDecodeResult firered_result(const std::string& text, int token_count,
                                         int sample_count, int maximum_length) {
    if (sample_count < 400 || token_count < 0 || maximum_length < 2)
        throw std::runtime_error("Invalid FireRed decoder input or capacity");
    const int frames = 1 + (sample_count - 400) / 160;
    const int budget = std::min(static_cast<int>(frames / 100.0 * 8), maximum_length / 2);
    if (token_count >= budget || text.empty() != (token_count == 0))
        throw std::runtime_error("FireRed output may be truncated or lacks tokens");
    if (text.find("\xef\xbf\xbd") != std::string::npos ||
        correction_rejection_reason(text, text) == "invalid_utf8")
        throw std::runtime_error("Invalid FireRed output text");

    SpeechDecodeResult result;
    result.success = true;
    result.language = "auto";
    result.text = text;
    if (!text.empty()) result.tokens.push_back({text, 0, sample_count / 16.0, 0, true});
    return result;
}
