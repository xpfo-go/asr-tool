#pragma once

#include "src/domains/transcription/speech_decoder.hpp"
#include <cstdint>
#include <string>
#include <vector>

struct whisper_context;

namespace whisper_decoder {

using PromptContext = SpeechPromptContext;
using DecodeResult = SpeechDecodeResult;

DecoderAdapter adapter(asr::inference::Selection device);

class Decoder final : public SpeechDecoder {
public:
    Decoder(const std::string& model_path, Backend backend, bool acoustic_timestamps, int index = 0);
    ~Decoder();
    Decoder(const Decoder&) = delete;
    Decoder& operator=(const Decoder&) = delete;

    bool is_ready() const override { return ctx_ != nullptr; }
    bool prompt_truncated(const std::string& text) const override;
    DecodeResult decode(const float* samples, int count, const std::string& language,
                        const PromptContext& prompt, const DecodingSettings& settings,
                        int beam_size, const std::string& previous_language,
                        const CancellationCheck& cancelled) override;
    DecodeResult retry_current_window(const float* samples, int count, const std::string& language,
                                      const PromptContext& prompt, const DecodingSettings& settings,
                                      const CancellationCheck& cancelled) override;

private:
    DecodeResult decode_window(const float* samples, int count, const std::string& language,
                               const PromptContext& prompt, const DecodingSettings& settings,
                               int beam_size, const std::string& previous_language,
                               const CancellationCheck& cancelled, bool retry_current);
    std::vector<int32_t> tokenize(const std::string& text) const;
    whisper_context* ctx_ = nullptr;
};

}  // namespace whisper_decoder
