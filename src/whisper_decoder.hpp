#pragma once

#include "cancellation.hpp"
#include "meeting.hpp"
#include <whisper.h>

#include <string>
#include <vector>

namespace whisper_decoder {

struct DecodeResult {
    std::vector<TimedText> tokens;
    std::vector<ScoredToken> scores;
    std::string text;
    std::string language;
    double confidence = 0.0;
    double repetition = 0.0;
    bool repetitive = false;
    bool success = false;
    int confident_language = -1;
};

std::vector<whisper_token> tokenize(whisper_context* ctx, const std::string& text);
DecodeResult decode(whisper_context* ctx, const float* samples, int count,
                    const std::string& language, const std::vector<whisper_token>& prompt,
                    const DecodingSettings& settings, int beam_size, int previous_language,
                    const CancellationCheck& cancelled);

}  // namespace whisper_decoder
