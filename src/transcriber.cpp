#include "transcriber.hpp"

#include "audio.hpp"
#include "diarizer.hpp"
#include "meeting.hpp"
#include "whisper_decoder.hpp"

#include <whisper.h>

#include <algorithm>
#include <cstdio>
#include <limits>
#include <memory>
#include <thread>

namespace {

using whisper_decoder::DecodeResult;
using whisper_decoder::decode;
using whisper_decoder::tokenize;

constexpr double SAMPLE_RATE = 16000.0;
#ifdef ASR_EXPERIMENT_VAD_THRESHOLD
constexpr float VAD_THRESHOLD = ASR_EXPERIMENT_VAD_THRESHOLD;
#else
constexpr float VAD_THRESHOLD = 0.5f;
#endif

struct WindowResult {
    DecodeResult decoded;
    std::vector<whisper_token> prompt;
    std::vector<std::string> reasons;
    bool local_review = false;
};

void record_review(TranscriptionResult& result, const SpeechWindow& window,
                   const DecodeResult& original, const DecodeResult& candidate,
                   const std::string& guard, bool score_supported, bool selected) {
    DecodingReview review{window.audio.start_ms, window.audio.end_ms,
        original.text, candidate.text, original.confidence, candidate.confidence, selected, {}};
    if (!candidate.success) {
        review.rejection_reasons.push_back("decode_failed");
    } else if (!selected) {
        if (!guard.empty()) review.rejection_reasons.push_back(guard);
        if (candidate.repetitive) review.rejection_reasons.push_back("repetitive_candidate");
        if (candidate.repetition > original.repetition)
            review.rejection_reasons.push_back("repetition_increased");
        if (!score_supported) review.rejection_reasons.push_back("insufficient_score_gain");
        if (candidate.text == original.text) review.rejection_reasons.push_back("unchanged");
    }
    result.decoding_reviews.push_back(std::move(review));
}


}  // namespace

struct Transcriber::Impl {
    whisper_context* ctx = nullptr;
    using Vad = std::unique_ptr<whisper_vad_context, decltype(&whisper_vad_free)>;
    Vad vad{nullptr, whisper_vad_free};
    std::string language;
    std::string prompt;
    std::filesystem::path model_path;
    bool speakers = true;
    DecodingSettings decoding_settings;

    ~Impl() {
        if (ctx) {
            whisper_free(ctx);
        }
    }
};

Transcriber::Transcriber(const std::string& model_path, const std::string& language,
                         const std::string& prompt, Backend backend, bool speakers)
    : impl_(std::make_unique<Impl>()) {
    impl_->language = language;
    impl_->prompt = prompt;
    impl_->model_path = model_path;
    impl_->speakers = speakers;
    impl_->decoding_settings.threads = std::clamp(static_cast<int>(std::thread::hardware_concurrency()), 1, 8);
    impl_->decoding_settings.acoustic_timestamps = speakers;
    impl_->decoding_settings.requested_language = language;
    impl_->decoding_settings.vad_threshold = VAD_THRESHOLD;
#ifdef ASR_EXPERIMENT_NO_HISTORY
    impl_->decoding_settings.history_prompt = false;
#endif
    impl_->decoding_settings.backend = backend == Backend::CPU ? "cpu" :
                                      backend == Backend::CUDA ? "cuda" :
                                      backend == Backend::CoreML ? "coreml+metal" : "metal";
    auto vad_params = whisper_vad_default_context_params();
    vad_params.use_gpu = false;
    vad_params.n_threads = 2;
    const auto vad_path = impl_->model_path.parent_path() / "ggml-silero-v6.2.0.bin";
    impl_->vad.reset(whisper_vad_init_from_file_with_params(vad_path.string().c_str(), vad_params));
    if (!impl_->vad) {
        error_message_ = "本地 VAD 模型缺失或损坏，请运行 asr-tool --prepare-models";
        return;
    }
    auto params = whisper_context_default_params();
    params.use_gpu = backend != Backend::CPU;
    if (speakers) {
        params.flash_attn = false;
        params.dtw_token_timestamps = true;
        params.dtw_aheads_preset = impl_->model_path.filename().string().find("turbo") != std::string::npos
            ? WHISPER_AHEADS_LARGE_V3_TURBO : WHISPER_AHEADS_LARGE_V3;
    }
    impl_->ctx = whisper_init_from_file_with_params(model_path.c_str(), params);
    if (!impl_->ctx) {
        error_message_ = "无法加载模型: " + model_path;
        return;
    }
    ready_ = true;
}

Transcriber::~Transcriber() = default;

TranscriptionResult Transcriber::transcribe(const std::filesystem::path& audio_path,
                                             const CancellationCheck& cancelled) {
    try {
        const auto samples = AudioReader(audio_path, true, cancelled).read_all(cancelled);
        // Gain adjustment helps quiet speech but must not change the voice embeddings.
        const auto original_samples = AudioReader(audio_path, false, cancelled).read_all(cancelled);
        if (samples.size() != original_samples.size()) {
            error_message_ = "Audio normalization changed the recording duration";
            return {};
        }
        auto result = transcribe_samples_impl(samples, original_samples, true, cancelled);
        result.decoding_settings.volume_normalization = true;
        return result;
    } catch (const OperationCancelled&) {
        throw;
    } catch (const std::exception& e) {
        error_message_ = e.what();
        return {};
    } catch (...) {
        error_message_ = "Transcription failed; check audio, models, and temporary-directory permissions";
        return {};
    }
}

TranscriptionResult Transcriber::transcribe_samples(const std::vector<float>& samples) {
    // Live review already compares against the streaming result. Extra decoding
    // here would perturb the sampler used by the next live utterance.
    return transcribe_samples_impl(samples, samples, false);
}

TranscriptionResult Transcriber::transcribe_samples_impl(const std::vector<float>& samples,
                                                        const std::vector<float>& original_samples,
                                                        bool offline, const CancellationCheck& cancelled) {
    check_cancelled(cancelled);
    TranscriptionResult result;
    result.model_name = impl_->model_path.stem().string();
    result.decoding_settings = impl_->decoding_settings;
    result.decoding_settings.local_token_selection = offline;
    result.duration_seconds = samples.size() / SAMPLE_RATE;
    if (!ready_) {
        return result;
    }
    const auto model_dir = impl_->model_path.parent_path();
    error_message_.clear();
    if (samples.size() > static_cast<size_t>((std::numeric_limits<int>::max)())) {
        error_message_ = "Audio exceeds the VAD sample limit; split the recording before transcription";
        return result;
    }
    auto speech_params = whisper_vad_default_params();
    speech_params.threshold = impl_->decoding_settings.vad_threshold;
    speech_params.min_speech_duration_ms = 200;
    speech_params.min_silence_duration_ms = 300;
    speech_params.speech_pad_ms = 200;
    using Speech = std::unique_ptr<whisper_vad_segments, decltype(&whisper_vad_free_segments)>;
    std::vector<TimeRange> spans;
    // Leveling may move VAD decisions in either direction. Preserve speech found
    // in the original audio as well as the newly recovered quiet speech.
    const std::vector<float>* vad_inputs[] = {&samples, &original_samples};
    for (int pass = 0; pass < (offline ? 2 : 1); ++pass) {
        check_cancelled(cancelled);
        const auto& input = *vad_inputs[pass];
        Speech speech(whisper_vad_segments_from_samples(impl_->vad.get(), speech_params, input.data(),
                                                       static_cast<int>(input.size())),
                      whisper_vad_free_segments);
        if (!speech) {
            error_message_ = "语音活动检测失败";
            return result;
        }
        for (int i = 0; i < whisper_vad_segments_n_segments(speech.get()); ++i) {
            spans.push_back({whisper_vad_segments_get_segment_t0(speech.get(), i) * 10.0,
                             whisper_vad_segments_get_segment_t1(speech.get(), i) * 10.0});
        }
    }
    check_cancelled(cancelled);
    if (spans.empty()) {
        result.success = true;
        result.warnings.push_back("未检测到语音");
        return result;
    }
    std::vector<SpeakerTurn> turns;
    if (impl_->speakers) {
        std::string error;
        turns = diarize(original_samples, model_dir, error, result.speaker_model);
        check_cancelled(cancelled);
        result.speaker_turns = turns;
        result.speakers_available = !turns.empty();
        if (!error.empty()) {
            result.warnings.push_back(error);
            (void)fprintf(stderr, "[WARN] %s\n", error.c_str());
        }
    }
    const auto windows = plan_speech_windows(spans, result.duration_seconds * 1000.0, turns);
    result.decoding_settings.speaker_aware_windows = !turns.empty();
    // Freeze ASR windows before reviewing labels so speaker corrections cannot alter the words.
    if (!turns.empty()) {
        std::string error;
        refine_diarization(original_samples, model_dir, turns, error);
        check_cancelled(cancelled);
        result.speaker_turns = turns;
        if (!error.empty()) {
            result.warnings.push_back(error);
            (void)fprintf(stderr, "[WARN] %s\n", error.c_str());
        }
    }
    result.language = impl_->language;
    (void)fprintf(stderr, "[INFO] 转写语言: %s（保留原语言）\n", impl_->language.c_str());
    auto user_prompt = tokenize(impl_->ctx, impl_->prompt);
    if (user_prompt.size() > 160) {
        user_prompt.erase(user_prompt.begin(), user_prompt.end() - 160);
        result.warnings.push_back("prompt 超过 160 tokens，仅使用末尾术语；请缩短提示文本");
    }
    std::vector<whisper_token> history;
    std::vector<WindowResult> first_pass;
    first_pass.reserve(windows.size());
    double previous_end = -10000.0;
    int previous_language = -1;
    for (size_t i = 0; i < windows.size(); ++i) {
        const auto& window = windows[i];
        if (window.audio.start_ms - previous_end > 5000.0) {
            history.clear();
        }
        auto prompt = history;
        prompt.insert(prompt.end(), user_prompt.begin(), user_prompt.end());
        const size_t begin = static_cast<size_t>(window.audio.start_ms * SAMPLE_RATE / 1000.0);
        const size_t end = std::min(samples.size(), static_cast<size_t>(window.audio.end_ms * SAMPLE_RATE / 1000.0));
        const auto& settings = impl_->decoding_settings;
        auto decoded = decode(impl_->ctx, samples.data() + begin, static_cast<int>(end - begin),
                              impl_->language, prompt, impl_->decoding_settings,
                              0, previous_language, cancelled);
        ++result.decoded_windows;
        const int confident_language = decoded.confident_language;
        bool review = !decoded.success || decoded.confidence < settings.review_threshold || decoded.repetitive;
        bool correction_rejected = false;
        const bool local_review = offline && !review && has_weak_token_span(decoded.scores);
        if (review) {
            ++result.retried_windows;
            const auto retry = decode(impl_->ctx, samples.data() + begin, static_cast<int>(end - begin),
                                      decoded.success ? decoded.language : impl_->language, prompt,
                                      settings, settings.retry_beam_size, -1, cancelled);
            const auto guard = decoded.success ? correction_rejection_reason(decoded.text, retry.text) : "";
            const bool safe = guard.empty();
            const bool score_supported =
                retry.confidence > decoded.confidence + settings.correction_confidence_gain;
            const bool selected = retry.success && (!decoded.success ||
                (safe && !retry.repetitive && retry.repetition <= decoded.repetition &&
                 score_supported));
            record_review(result, window, decoded, retry, guard, score_supported, selected);
            if (selected) {
                if (retry.text != decoded.text && decoded.success) {
                    result.corrections.push_back({window.audio.start_ms, window.audio.end_ms,
                                                   decoded.text, retry.text, "local_beam_redecode"});
                }
                decoded = retry;
            }
            review = decoded.confidence < settings.review_threshold || decoded.repetitive;
            correction_rejected = retry.success && !safe;
        }
        if (!decoded.success) {
            error_message_ = "片段转写失败，未生成完整结果: " + std::to_string(window.audio.start_ms / 1000.0) + "s";
            return result;
        }
        if (!review && confident_language >= 0) previous_language = confident_language;
        const size_t accepted_begin = result.full_text.size();
        std::vector<std::string> reasons;
        if (decoded.confidence < settings.review_threshold) reasons.push_back("low_asr_confidence");
        if (decoded.repetitive) reasons.push_back("repetition");
        if (correction_rejected) reasons.push_back("correction_rejected");
        append_decoded_window(result, decoded.tokens, window, turns, decoded.confidence,
                               reasons);
        history = review || !settings.history_prompt ? std::vector<whisper_token>{}
                         : tokenize(impl_->ctx, result.full_text.substr(accepted_begin));
        if (i == 0) result.language = decoded.language;
        else if (result.language != decoded.language) result.language = "mixed";
        if (history.size() > 64) {
            history.erase(history.begin(), history.end() - 64);
        }
        previous_end = window.audio.end_ms;
        first_pass.push_back({std::move(decoded), std::move(prompt), std::move(reasons), local_review});
        (void)fprintf(stderr, "[INFO] 转写: %zu/%zu (%.0f%%)%s\n", i + 1, windows.size(),
                      window.ownership.end_ms / (result.duration_seconds * 1000.0) * 100.0,
                      review ? " [自动选优完成]" : "");
    }
    // Beam retries advance Whisper's shared sampler state, even when rejected.
    // Finish the initial transcript first so extra review cannot perturb later windows.
    result.segments.clear();
    result.full_text.clear();
    for (size_t i = 0; i < windows.size(); ++i) {
        check_cancelled(cancelled);
        auto& saved = first_pass[i];
        auto& decoded = saved.decoded;
        const auto& window = windows[i];
        if (saved.local_review) {
            ++result.retried_windows;
            ++result.local_retry_windows;
            const size_t begin = static_cast<size_t>(window.audio.start_ms * SAMPLE_RATE / 1000.0);
            const size_t end = std::min(samples.size(), static_cast<size_t>(window.audio.end_ms * SAMPLE_RATE / 1000.0));
            const auto& settings = impl_->decoding_settings;
            auto retry = decode(impl_->ctx, samples.data() + begin, static_cast<int>(end - begin),
                                decoded.language, saved.prompt, settings, settings.retry_beam_size, -1, cancelled);
            const auto guard = correction_rejection_reason(decoded.text, retry.text);
            const bool safe = guard.empty();
            const bool local_support = retry.confidence >= decoded.confidence &&
                local_correction_is_supported(decoded.scores, retry.scores);
            const bool score_supported =
                retry.confidence > decoded.confidence + settings.correction_confidence_gain || local_support;
            const bool selected = retry.success && safe && !retry.repetitive &&
                                  retry.repetition <= decoded.repetition && score_supported;
            record_review(result, window, decoded, retry, guard, score_supported, selected);
            if (selected) {
                if (retry.text != decoded.text) {
                    result.corrections.push_back({window.audio.start_ms, window.audio.end_ms,
                        decoded.text, retry.text, local_support ? "local_token_redecode" : "local_beam_redecode"});
                }
                decoded = std::move(retry);
            } else if (retry.success && !safe) {
                saved.reasons.push_back("correction_rejected");
            }
            (void)fprintf(stderr, "[INFO] 自动选优: %zu/%zu\n", i + 1, windows.size());
        }
        append_decoded_window(result, decoded.tokens, window, turns, decoded.confidence, saved.reasons);
    }
    std::stable_sort(result.corrections.begin(), result.corrections.end(), [](const auto& a, const auto& b) {
        return a.start_ms < b.start_ms;
    });
    result.success = true;
    return result;
}
