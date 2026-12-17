#pragma once

#include "cancellation.hpp"
#include "meeting.hpp"
#include "pcm_view.hpp"

#include <filesystem>
#include <memory>
#include <vector>

class SpeechDetector {
public:
    virtual ~SpeechDetector() = default;
    virtual std::vector<TimeRange> detect(PcmView samples, float threshold,
                                          const CancellationCheck& cancelled = {}) = 0;
};

std::unique_ptr<SpeechDetector> make_whisper_speech_detector(const std::filesystem::path& model_path);
std::unique_ptr<SpeechDetector> make_onnx_speech_detector(const std::filesystem::path& model_path);
