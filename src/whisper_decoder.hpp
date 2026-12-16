#pragma once

#include "cancellation.hpp"
#include "meeting.hpp"
#include <cstdint>
#include <string>
#include <vector>

struct whisper_context;

namespace whisper_decoder {

struct PromptContext {
    std::string history;
    std::string terms;
};

struct DecodeResult {
    std::vector<TimedText> tokens;
    std::vector<ScoredToken> scores;
    std::string text;
    std::string language;
    double confidence = 0.0;
    double repetition = 0.0;
    bool repetitive = false;
    bool success = false;
    std::string confident_language;
};

class Decoder {
public:
    Decoder(const std::string& model_path, Backend backend, bool acoustic_timestamps);
    ~Decoder();
    Decoder(const Decoder&) = delete;
    Decoder& operator=(const Decoder&) = delete;

    bool is_ready() const { return ctx_ != nullptr; }
    bool prompt_truncated(const std::string& text) const;
    DecodeResult decode(const float* samples, int count, const std::string& language,
                        const PromptContext& prompt, const DecodingSettings& settings,
                        int beam_size, const std::string& previous_language,
                        const CancellationCheck& cancelled);

private:
    std::vector<int32_t> tokenize(const std::string& text) const;
    whisper_context* ctx_ = nullptr;
};

}  // namespace whisper_decoder
