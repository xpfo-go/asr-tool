#pragma once

#include "src/contracts/native/cancellation.hpp"
#include "src/domains/transcription/windows.hpp"
#include "src/domains/correction/review.hpp"

#include "src/domains/transcription/inference.hpp"
#include <memory>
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

    // Valid directly after a successful decode of the same immutable samples.
    virtual SpeechDecodeResult retry_current_window(const float* samples, int count, const std::string& language,
                                                     const SpeechPromptContext& prompt, const DecodingSettings& settings,
                                                     const CancellationCheck& cancelled) {
        return decode(samples, count, language, prompt, settings, settings.retry_beam_size, {}, cancelled);
    }
};

// Keep model loading lazy until file preprocessing has released its PCM buffers.
struct DecoderAdapter {
    std::string engine;
    asr::inference::Selection device;
    std::function<std::unique_ptr<SpeechDecoder>(
        const std::string&, const asr::inference::Selection&, bool)> load;
};
