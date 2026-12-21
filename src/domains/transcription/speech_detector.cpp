#include "src/domains/transcription/speech_detector.hpp"
#include "src/domains/transcription/vad.hpp"

#include <whisper.h>

#include <limits>
#include <memory>
#include <stdexcept>

namespace {

class WhisperSpeechDetector final : public SpeechDetector {
public:
    explicit WhisperSpeechDetector(const std::filesystem::path& model_path)
        : context_(nullptr, whisper_vad_free) {
        auto params = whisper_vad_default_context_params();
        params.use_gpu = false;
        params.n_threads = 2;
        context_.reset(whisper_vad_init_from_file_with_params(model_path.string().c_str(), params));
        if (!context_) throw std::invalid_argument("Missing or invalid Whisper VAD model");
    }

    std::vector<TimeRange> detect(PcmView samples, float threshold,
                                  const CancellationCheck& cancelled) override {
        check_cancelled(cancelled);
        if (samples.size() > static_cast<size_t>((std::numeric_limits<int>::max)()))
            throw std::runtime_error("Audio exceeds the VAD sample limit");
        auto params = whisper_vad_default_params();
        params.threshold = threshold;
        params.min_speech_duration_ms = 200;
        params.min_silence_duration_ms = 300;
        params.speech_pad_ms = 200;
        using Segments = std::unique_ptr<whisper_vad_segments, decltype(&whisper_vad_free_segments)>;
        Segments segments(whisper_vad_segments_from_samples(context_.get(), params, samples.data(),
                                                            static_cast<int>(samples.size())),
                          whisper_vad_free_segments);
        check_cancelled(cancelled);
        if (!segments) throw std::runtime_error("Speech activity detection failed");
        std::vector<TimeRange> spans;
        for (int i = 0; i < whisper_vad_segments_n_segments(segments.get()); ++i) {
            spans.push_back({whisper_vad_segments_get_segment_t0(segments.get(), i) * 10.0,
                             whisper_vad_segments_get_segment_t1(segments.get(), i) * 10.0});
        }
        return spans;
    }

private:
    std::unique_ptr<whisper_vad_context, decltype(&whisper_vad_free)> context_;
};

class OnnxSpeechDetector final : public SpeechDetector {
public:
    explicit OnnxSpeechDetector(std::filesystem::path model_path) : model_path_(std::move(model_path)) {
        if (!std::filesystem::is_regular_file(model_path_))
            throw std::invalid_argument("Missing ONNX VAD model");
    }

    std::vector<TimeRange> detect(PcmView samples, float threshold,
                                  const CancellationCheck& cancelled) override {
        return detect_speech(samples, model_path_, threshold, cancelled);
    }

private:
    std::filesystem::path model_path_;
};

}  // namespace

std::unique_ptr<SpeechDetector> make_whisper_speech_detector(const std::filesystem::path& model_path) {
    return std::make_unique<WhisperSpeechDetector>(model_path);
}

std::unique_ptr<SpeechDetector> make_onnx_speech_detector(const std::filesystem::path& model_path) {
    return std::make_unique<OnnxSpeechDetector>(model_path);
}
