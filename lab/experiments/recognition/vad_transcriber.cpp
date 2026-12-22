#include "src/domains/transcripts/output.hpp"
#include "src/domains/transcription/speech_detector.hpp"
#include "src/domains/transcription/transcriber.hpp"
#include "src/adapters/recognition/whisper/whisper_decoder.hpp"

#include <cstdio>
#include <memory>
#include <stdexcept>
#include <string>

namespace {

class ControlledDetector final : public SpeechDetector {
public:
    explicit ControlledDetector(std::string behavior) : behavior_(std::move(behavior)) {}

    std::vector<TimeRange> detect(PcmView, float,
                                  const CancellationCheck&) override {
        ++calls;
        if (behavior_ == "failure") throw std::runtime_error("Injected detector failure");
        if (behavior_ == "cancel") throw OperationCancelled{};
        return {};
    }

    int calls = 0;

private:
    std::string behavior_;
};

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc != 6)
            throw std::runtime_error("Expected ASR_MODEL VAD_MODEL AUDIO whisper|onnx|empty|failure|cancel OUTPUT");
        const std::string mode = argv[4];
        std::unique_ptr<SpeechDetector> detector;
        ControlledDetector* controlled = nullptr;
        if (mode == "whisper") detector = make_whisper_speech_detector(argv[2]);
        else if (mode == "onnx") detector = make_onnx_speech_detector(argv[2]);
        else if (mode == "empty" || mode == "failure" || mode == "cancel") {
            auto instance = std::make_unique<ControlledDetector>(mode);
            controlled = instance.get();
            detector = std::move(instance);
        } else throw std::runtime_error("Unknown detector");
        Transcriber transcriber(argv[1], "auto", "", whisper_decoder::adapter({}), false, std::move(detector));
        if (!transcriber.is_ready()) throw std::runtime_error(transcriber.error_message());
        try {
            const auto result = transcriber.transcribe(argv[3]);
            if (mode == "cancel") throw std::runtime_error("Cancellation was ignored");
            if (mode == "failure") {
                if (result.success || transcriber.error_message() != "语音活动检测失败" || controlled->calls != 1)
                    throw std::runtime_error("Detector failure was not reported");
                return 0;
            }
            if (!result.success) throw std::runtime_error(transcriber.error_message());
            if (mode == "empty") {
                if (controlled->calls != 2 || !result.full_text.empty() || result.warnings.empty())
                    throw std::runtime_error("Empty detector result was not handled");
                return 0;
            }
            if (result.full_text.empty() || result.segments.empty())
                throw std::runtime_error("Real detector produced no transcript");
            if (!write_output(result, OutputFormat::Json, argv[5]))
                throw std::runtime_error("Could not write transcript");
        } catch (const OperationCancelled&) {
            if (mode != "cancel" || controlled->calls != 1) throw;
        }
        return 0;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "[ERROR] %s\n", error.what());
        return 1;
    }
}
