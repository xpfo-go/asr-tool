#pragma once

#include "cancellation.hpp"
#include "meeting.hpp"

#include <optional>
#include <string>
#include <vector>

struct SpeechPromptContext {
    std::string history;
    std::string terms;
};

struct SpeechDecodeResult {
    // Successful token text must concatenate to text, including whitespace.
    // Token times are relative to the input window, in milliseconds. Invalid
    // times may be approximated and marked for review by the transcription flow.
    std::vector<TimedText> tokens;
    std::vector<ScoredToken> scores;
    std::string text;
    std::string language;
    std::optional<double> confidence;
    double repetition = 0.0;
    bool repetitive = false;
    bool success = false;
    std::string confident_language;
};

class SpeechDecoder {
public:
    virtual ~SpeechDecoder() = default;
    virtual bool is_ready() const = 0;
    virtual bool prompt_truncated(const std::string& text) const = 0;
    virtual SpeechDecodeResult decode(const float* samples, int count, const std::string& language,
                                      const SpeechPromptContext& prompt, const DecodingSettings& settings,
                                      int beam_size, const std::string& previous_language,
                                      const CancellationCheck& cancelled) = 0;
};
