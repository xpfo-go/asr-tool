#pragma once

#include "src/adapters/platform/platform.hpp"
#include "src/adapters/recognition/qwen/qwen_live.hpp"
#include "src/adapters/recognition/whisper/whisper_decoder.hpp"
#include "src/adapters/recognition/zipformer/streaming.hpp"
#include "src/domains/dictation/runtime.hpp"
#include "src/domains/models/model_manager.hpp"
#include "src/domains/models/x_asr_model.hpp"
#include "src/domains/transcription/transcriber.hpp"

#include <atomic>
#include <ostream>

namespace asr::inference {

// Weights live for the service lifetime. Every session gets a fresh queue
// and streaming state. Reconnect a failed review worker only between sessions.
class LiveRuntime {
public:
    LiveRuntime(LivePlan plan, const std::filesystem::path& directory, const std::string& prompt,
                EndpointMode mode, std::filesystem::path cached_x_asr = {})
        : plan_(plan), mode_(mode) {
        const bool x_asr = plan.profile == LiveProfile::XAsr;
        const bool english = plan.profile == LiveProfile::English;
        if (x_asr && (!prompt.empty() || mode == EndpointMode::ContinuousBilingual || !directory.empty()))
            throw std::invalid_argument("X-ASR requires its own directory, endpoint mode and empty acoustic prompt");
        if (!x_asr && mode != EndpointMode::Restart && plan.profile != LiveProfile::Bilingual)
            throw std::invalid_argument("Continuous dictation requires bilingual Qwen review");
        const bool prepare = x_asr ? cached_x_asr.empty() && !std::getenv("ASR_X_ASR_HOME") : directory.empty();
        if (prepare && !prepare_profile(plan.resources())) throw std::runtime_error("Unable to prepare speech models");

        std::filesystem::path stream;
        auto kind = StreamingModelKind::Bilingual;
        if (x_asr) {
            stream = cached_x_asr.empty() ? x_asr_directory() : cached_x_asr;
            kind = StreamingModelKind::XAsr480;
            if (mode == EndpointMode::Restart) mode_ = EndpointMode::ContinuousBilingual;
        } else {
            const auto model = get_default_model_path(directory);
            if (english && !english_streaming_model_ready(model.parent_path()))
                throw std::runtime_error("Prepare the English streaming model before English dictation");
            if (english) kind = StreamingModelKind::English;
            stream = model.parent_path() / (english ? ENGLISH_STREAMING_MODEL_DIRECTORY : STREAMING_MODEL_DIRECTORY);
            // Sherpa does not expose ChunkShift. Only accept the verified 32-frame encoder.
            if (mode_ == EndpointMode::ContinuousBilingual &&
                source_sha256(stream / "encoder-epoch-99-avg-1.int8.onnx", {}) !=
                "8fa764187a261844f859d7143ebaa563af5d10adfece4c18a8f414c88cba2a9b")
                throw std::runtime_error("Unsupported encoder for continuous dictation");
            if (!plan.qwen()) {
                auto device = whisper_device("auto", std::filesystem::file_size(model));
                whisper_ = std::make_unique<Transcriber>(model.string(), "auto", prompt,
                                                         whisper_decoder::adapter(device), false);
                if (!whisper_->prepare_decoder()) throw std::runtime_error(whisper_->error_message());
            }
        }
        stream_ = std::make_unique<StreamingModel>(stream, prompt, kind);
    }

    void prepare_session() {
        if (plan_.qwen() && (!qwen_ || !qwen_->connected()))
            qwen_ = std::make_unique<QwenLive>(plan_.profile == LiveProfile::English);
    }

    LiveReviewResult review(const std::vector<float>& audio, const std::atomic<bool>& cancelled) {
        if (plan_.profile == LiveProfile::XAsr) return {"", false, "streaming_final"};
        if (plan_.qwen()) return qwen_->review(audio);
        const auto result = whisper_->transcribe_samples(audio, [&] { return cancelled.load(std::memory_order_relaxed); });
        if (!result.success) throw std::runtime_error(whisper_->error_message());
        return assess_live_review(result);
    }

    StreamingTranscriber session(LiveReviewQueue& queue, LiveReviewQueue::Sink emit, PreviewLevel level) const {
        return StreamingTranscriber(*stream_, queue, std::move(emit), level, mode_);
    }

    void describe(std::ostream& out) const {
        out << R"(,"sentence_endpoints":)" << (mode_ == EndpointMode::ContinuousSentence ? "true" : "false")
            << R"(,"profile":")" << plan_.resources() << R"(","selection_reason":")" << plan_.reason
            << R"(","stream_engine":"sherpa-onnx","stream_backend":"cpu","review_engine":")"
            << (plan_.qwen() ? "qwen-mlx" : whisper_ ? "whisper.cpp" : "none")
            << R"(","review_backend":")" << (qwen_ ? qwen_->backend() :
                 whisper_ ? name(whisper_->device().backend) : "none") << '"';
    }
private:
    LivePlan plan_;
    EndpointMode mode_;
    std::unique_ptr<StreamingModel> stream_;
    std::unique_ptr<Transcriber> whisper_;
    std::unique_ptr<QwenLive> qwen_;
};

}  // namespace asr::inference
