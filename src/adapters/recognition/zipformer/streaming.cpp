#include "src/adapters/recognition/zipformer/streaming.hpp"

#include <sherpa-onnx/c-api/c-api.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <optional>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace {

// X-ASR uses a leading space on word-start pieces. Sherpa strips it from
// the rendered string, but preserves it in the individual token strings.
bool joins_previous(char tail, const SherpaOnnxOnlineRecognizerResult& result) {
    if (!tail || !result.text[0] || !result.tokens_arr || result.count <= 0 || !result.tokens_arr[0])
        return false;
    const std::string_view token(result.tokens_arr[0]);
    const std::string_view text(result.text);
    for (const auto mark : {",", ".", "!", "?", ";", ":", "，", "。", "！", "？", "；", "：", "、"}) {
        if (text.find(mark) == 0) return true;
    }
    auto letter = [](char c) { return ('a' <= c && c <= 'z') || ('A' <= c && c <= 'Z'); };
    return letter(tail) && (letter(text.front()) || text.front() == '\'') &&
           !token.empty() && token.front() == text.front();
}

// Causal peak follower for low-level microphone previews. Never normalize
// normal speech or hold audio while estimating its level. Keep one envelope
// across utterances so a recognizer reset cannot cause a gain jump.
class QuietPreview {
public:
    float apply(float sample) {
        const float magnitude = std::abs(sample);
        if (magnitude >= .125f) hold_ = LIVE_SAMPLE_RATE;
        if (hold_) {
            --hold_;
            peak_ = .25f;
            return sample;
        }
        // 12 dB/s release at 16 kHz. Limit gain to 8x and the boosted
        // peak to 0.25 full scale. A sudden louder sample takes priority.
        peak_ = std::max({magnitude, .25f / 8, peak_ * .99991366f});
        return sample * (.25f / peak_);
    }

private:
    int hold_ = LIVE_SAMPLE_RATE;
    float peak_ = .25f;
};

std::string hotwords(std::string prompt) {
    if (prompt.size() > 4096) throw std::invalid_argument("Terminology prompt exceeds 4096 bytes");
    for (const std::string delimiter : {",", ";", "\xe3\x80\x81", "\xef\xbc\x8c", "\xef\xbc\x9b"}) {
        size_t offset = 0;
        while ((offset = prompt.find(delimiter, offset)) != std::string::npos) {
            prompt.replace(offset, delimiter.size(), "\n");
            ++offset;
        }
    }
    return prompt;
}

}  // namespace

struct StreamingModel::Impl {
    using Recognizer = std::unique_ptr<const SherpaOnnxOnlineRecognizer,
                                      decltype(&SherpaOnnxDestroyOnlineRecognizer)>;
    Recognizer recognizer{nullptr, SherpaOnnxDestroyOnlineRecognizer};
    size_t shift_samples = 0;
    bool x_asr = false;

    Impl(const std::filesystem::path& model_directory, const std::string& prompt, StreamingModelKind kind,
         std::chrono::milliseconds trailing_silence);
};

struct StreamingTranscriber::Impl {
    using Stream = std::unique_ptr<const SherpaOnnxOnlineStream, decltype(&SherpaOnnxDestroyOnlineStream)>;
    std::shared_ptr<const StreamingModel::Impl> model;
    Stream stream{nullptr, SherpaOnnxDestroyOnlineStream};
    LiveReviewQueue& review;
    LiveReviewQueue::Sink sink;
    std::vector<float> audio;
    std::optional<QuietPreview> quiet_preview;
    EndpointMode mode = EndpointMode::Restart;
    size_t processed = 0;
    char previous_tail = 0;
    bool join_previous = false;
    std::string text;
    uint64_t id = 1;
    uint32_t revision = 0;
    int64_t start = 0;
    bool finished = false;
    bool active = false;
    std::exception_ptr failure;

    Impl(std::shared_ptr<const StreamingModel::Impl> loaded, LiveReviewQueue& queue, LiveReviewQueue::Sink output)
        : model(std::move(loaded)), review(queue), sink(std::move(output)) {}

    const SherpaOnnxOnlineRecognizer* recognizer() const { return model->recognizer.get(); }

    void open() {
        stream.reset(SherpaOnnxCreateOnlineStream(recognizer()));
        if (!stream) throw std::runtime_error("Could not create local streaming recognizer state");
    }

    void decode() {
        while (SherpaOnnxIsOnlineStreamReady(recognizer(), stream.get())) {
            SherpaOnnxDecodeOnlineStream(recognizer(), stream.get());
            if (mode != EndpointMode::Restart) processed += model->shift_samples;
        }
    }

    void publish(bool endpoint = false, bool flush = false) {
        using Result = std::unique_ptr<const SherpaOnnxOnlineRecognizerResult,
                                       decltype(&SherpaOnnxDestroyOnlineRecognizerResult)>;
        Result result(SherpaOnnxGetOnlineStreamResult(recognizer(), stream.get()),
                      SherpaOnnxDestroyOnlineRecognizerResult);
        if (!result || !result->text) throw std::runtime_error("Missing streaming ASR result");
        if (text != result->text || endpoint) {
            text = result->text;
            join_previous = model->x_asr && joins_previous(previous_tail, *result);
            const auto received = start + static_cast<int64_t>(audio.size());
            const bool continuous = mode != EndpointMode::Restart;
            const auto end = continuous && !flush ? start + static_cast<int64_t>(processed) : received;
            sink({id, ++revision, LiveEventKind::Provisional, start, end, text, {}, {},
                  endpoint ? "endpoint" : "streaming", false, -1, continuous ? received : -1, join_previous});
        }
    }

    bool sentence_ended() const {
        if (mode != EndpointMode::ContinuousSentence || !processed || text.empty()) return false;
        // A trailing ASCII period may start a decimal or continue an abbreviation.
        for (std::string_view mark : {"。", "！", "？", "!", "?"})
            if (text.size() >= mark.size() && text.compare(text.size() - mark.size(), mark.size(), mark) == 0)
                return true;
        return false;
    }

    void complete(bool native_endpoint = false) {
        if (audio.empty()) return;
        const bool keep = native_endpoint && mode != EndpointMode::Restart;
        if (keep) {
            if (!processed || processed > audio.size()) throw std::runtime_error("Invalid streaming boundary");
            // After a full blank endpoint, return to the initial digital
            // silence fast path. Never discard a partial tail at stop: it
            // can still yield a token from the preceding speech on flush.
            if (!revision && std::all_of(audio.begin(), audio.end(), [](float s) { return s == 0; })) {
                start += static_cast<int64_t>(audio.size());
                audio.clear();
                processed = 0;
                previous_tail = 0;
                stream.reset();
                return;
            }
        } else {
            // Only a closed stream needs padding. Never send padding to review.
            const std::array<float, LIVE_SAMPLE_RATE> padding{};
            SherpaOnnxOnlineStreamAcceptWaveform(stream.get(), LIVE_SAMPLE_RATE, padding.data(), padding.size());
            SherpaOnnxOnlineStreamInputFinished(stream.get());
            decode();
        }
        publish(true, !keep);
        const auto count = keep ? processed : audio.size();
        const int64_t end = start + static_cast<int64_t>(count);
        std::vector<float> tail;
        if (keep) {
            // Reset retains unconsumed features. Carry the corresponding raw
            // samples forward for review without feeding them to sherpa twice.
            tail.assign(audio.begin() + count, audio.end());
            audio.resize(count);
            SherpaOnnxOnlineStreamReset(recognizer(), stream.get());
        } else {
            stream.reset();
        }
        review.submit({id, revision, start, end, text, std::move(audio), join_previous});
        previous_tail = keep && !text.empty() ? text.back() : 0;
        audio = std::move(tail);
        processed = 0;
        text.clear();
        start = end;
        ++id;
        revision = 0;
    }
};

StreamingModel::Impl::Impl(const std::filesystem::path& model_directory, const std::string& prompt,
                           StreamingModelKind kind, std::chrono::milliseconds trailing_silence) {
    if (trailing_silence.count() <= 0 || trailing_silence.count() > 2400)
        throw std::invalid_argument("Invalid trailing silence for streaming endpoint");
    const bool english = kind == StreamingModelKind::English;
    x_asr = kind == StreamingModelKind::XAsr480;
    // Sherpa's Zipformer and Zipformer2 advance by decode_chunk_len
    // frames of 10 ms, excluding lookahead. The service pins the weights.
    if (!english) shift_samples = (x_asr ? 48 : 32) * (LIVE_SAMPLE_RATE / 100);
    const std::string suffix = english ? "-epoch-99-avg-1-chunk-16-left-128" :
                               x_asr ? "" : "-epoch-99-avg-1";
    const auto encoder = (model_directory / ("encoder" + suffix + ".int8.onnx")).u8string();
    const auto decoder = (model_directory / ("decoder" + suffix + (english ? ".int8.onnx" : ".onnx"))).u8string();
    const auto joiner = (model_directory / ("joiner" + suffix + ".int8.onnx")).u8string();
    const auto tokens = (model_directory / "tokens.txt").u8string();
    const auto vocabulary = (model_directory / "bpe.vocab").u8string();
    for (const auto& path : {encoder, decoder, joiner, tokens}) {
        if (!std::filesystem::is_regular_file(std::filesystem::u8path(path))) throw std::runtime_error("Missing local model file: " + path);
    }
    if (!x_asr && !std::filesystem::is_regular_file(std::filesystem::u8path(vocabulary)))
        throw std::runtime_error("Missing local model file: " + vocabulary);
    if (x_asr && !prompt.empty()) throw std::invalid_argument("X-ASR does not support hotwords");
    const auto terminology = hotwords(prompt);
    SherpaOnnxOnlineRecognizerConfig config{};
    config.feat_config.sample_rate = LIVE_SAMPLE_RATE;
    config.feat_config.feature_dim = 80;
    config.model_config.transducer.encoder = encoder.c_str();
    config.model_config.transducer.decoder = decoder.c_str();
    config.model_config.transducer.joiner = joiner.c_str();
    config.model_config.tokens = tokens.c_str();
    config.model_config.provider = "cpu";
    config.model_config.num_threads = 2;
    if (x_asr) {
        config.decoding_method = "greedy_search";
    } else {
        config.model_config.modeling_unit = english ? "bpe" : "cjkchar+bpe";
        config.model_config.bpe_vocab = vocabulary.c_str();
        config.decoding_method = "modified_beam_search";
        config.max_active_paths = 4;
        config.hotwords_buf = terminology.c_str();
        config.hotwords_buf_size = static_cast<int32_t>(terminology.size());
        config.hotwords_score = 1.5f;
    }
    config.enable_endpoint = 1;
    config.rule1_min_trailing_silence = 2.4f;
    config.rule2_min_trailing_silence = std::chrono::duration<float>(trailing_silence).count();
    config.rule3_min_utterance_length = 10.0f;
    recognizer.reset(SherpaOnnxCreateOnlineRecognizer(&config));
    if (!recognizer) throw std::runtime_error("Could not initialize local streaming recognizer");
}

StreamingModel::StreamingModel(const std::filesystem::path& model_directory, const std::string& prompt,
                               StreamingModelKind kind, std::chrono::milliseconds trailing_silence)
    : impl_(std::make_shared<Impl>(model_directory, prompt, kind, trailing_silence)) {}

StreamingTranscriber::StreamingTranscriber(const StreamingModel& model, LiveReviewQueue& review,
                                           LiveReviewQueue::Sink sink, PreviewLevel level, EndpointMode mode)
    : impl_(std::make_unique<Impl>(model.impl_, review, std::move(sink))) {
    if (!impl_->sink) throw std::invalid_argument("Missing streaming event sink");
    if (mode != EndpointMode::Restart && !impl_->model->shift_samples)
        throw std::invalid_argument("Unsupported continuous streaming model");
    if (mode == EndpointMode::ContinuousSentence && !impl_->model->x_asr)
        throw std::invalid_argument("Sentence endpoints require X-ASR");
    impl_->mode = mode;
    if (level == PreviewLevel::BoostQuiet) impl_->quiet_preview.emplace();
}

StreamingTranscriber::StreamingTranscriber(const std::filesystem::path& model_directory,
                                           const std::string& prompt, LiveReviewQueue& review,
                                           LiveReviewQueue::Sink sink)
    : StreamingTranscriber(StreamingModel(model_directory, prompt), review, std::move(sink)) {}

StreamingTranscriber::~StreamingTranscriber() = default;

void StreamingTranscriber::push(const float* samples, size_t count) {
    if (impl_->failure) std::rethrow_exception(impl_->failure);
    if (impl_->active) throw std::logic_error("Streaming callbacks must not reenter the transcriber");
    if (impl_->finished) throw std::logic_error("Streaming audio is already closed");
    if (!samples && count) throw std::invalid_argument("Missing streaming PCM");
    impl_->active = true;
    try {
    constexpr size_t chunk = 2560;
    constexpr size_t maximum = 20 * LIVE_SAMPLE_RATE;
    for (size_t offset = 0; offset < count;) {
        const size_t size = std::min({chunk, count - offset, maximum - impl_->audio.size()});
        if (!impl_->stream && std::all_of(samples + offset, samples + offset + size,
                                          [](float sample) { return sample == 0.0f; })) {
            // Exact digital silence carries no speech. Advance the audio clock
            // without asking the recognizer to decode it as an utterance.
            impl_->start += static_cast<int64_t>(size);
            offset += size;
            continue;
        }
        if (!impl_->stream) impl_->open();
        impl_->audio.insert(impl_->audio.end(), samples + offset, samples + offset + size);
        // The review queue gets the original samples, including their level.
        const float* preview = samples + offset;
        std::array<float, chunk> adjusted;
        if (impl_->quiet_preview) {
            for (size_t i = 0; i < size; ++i) adjusted[i] = impl_->quiet_preview->apply(preview[i]);
            preview = adjusted.data();
        }
        SherpaOnnxOnlineStreamAcceptWaveform(impl_->stream.get(), LIVE_SAMPLE_RATE, preview,
                                             static_cast<int32_t>(size));
        impl_->decode();
        impl_->publish();
        if (impl_->audio.size() == maximum) {
            impl_->complete();
        } else if (impl_->sentence_ended() || SherpaOnnxOnlineStreamIsEndpoint(impl_->recognizer(), impl_->stream.get())) {
            impl_->complete(true);
        }
        offset += size;
    }
    impl_->active = false;
    } catch (...) {
        impl_->active = false;
        impl_->failure = std::current_exception();
        throw;
    }
}

void StreamingTranscriber::finish() {
    if (impl_->failure) std::rethrow_exception(impl_->failure);
    if (impl_->active) throw std::logic_error("Streaming callbacks must not reenter the transcriber");
    if (impl_->finished) return;
    impl_->active = true;
    try {
        impl_->complete();
        impl_->finished = true;
        impl_->active = false;
    } catch (...) {
        impl_->active = false;
        impl_->failure = std::current_exception();
        throw;
    }
}
