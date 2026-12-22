#include "src/domains/transcription/transcriber.hpp"

#include "src/adapters/media/audio.hpp"
#include "src/adapters/speakers/sherpa/diarizer.hpp"
#include "src/domains/correction/review.hpp"
#include "src/domains/transcripts/assembly.hpp"
#include "src/domains/transcripts/text.hpp"
#include "src/domains/transcription/speech_detector.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <limits>
#include <memory>
#include <optional>
#include <stdexcept>
#include <thread>
#include <utility>

namespace {

using DecodeResult = SpeechDecodeResult;

constexpr double SAMPLE_RATE = 16000.0;

bool valid_speaker_turns(const std::vector<SpeakerTurn>& turns, double duration_ms) {
    return std::all_of(turns.begin(), turns.end(), [duration_ms](const SpeakerTurn& turn) {
        return std::isfinite(turn.start_ms) && std::isfinite(turn.end_ms) &&
               std::isfinite(turn.confidence) && turn.start_ms >= 0 &&
               turn.end_ms > turn.start_ms && turn.end_ms <= duration_ms &&
               turn.speaker >= -1 && turn.original_speaker >= -1;
    });
}

void sort_speaker_turns(std::vector<SpeakerTurn>& turns) {
    std::stable_sort(turns.begin(), turns.end(), [](const SpeakerTurn& left, const SpeakerTurn& right) {
        return left.start_ms < right.start_ms;
    });
}
#ifdef ASR_EXPERIMENT_VAD_THRESHOLD
constexpr float VAD_THRESHOLD = ASR_EXPERIMENT_VAD_THRESHOLD;
#else
constexpr float VAD_THRESHOLD = 0.5f;
#endif

bool has_consistent_text(const DecodeResult& decoded) {
    if (!decoded.success) return true;
    if (!valid_utf8(decoded.text)) return false;
    std::string text;
    for (const auto& token : decoded.tokens) text += token.text;
    return text == decoded.text;
}

bool normalize_decoder_timing(DecodeResult& decoded, double duration_ms) {
    if (!decoded.success) return true;
    repair_token_timestamps(decoded.tokens, duration_ms);
    double previous_end = 0;
    for (const auto& token : decoded.tokens) {
        // The assembler attaches zero-duration tail text to the preceding segment.
        if (!std::isfinite(token.start_ms) || !std::isfinite(token.end_ms) ||
            token.start_ms < previous_end || token.end_ms < token.start_ms ||
            (token.end_ms == token.start_ms &&
             (token.end_ms != duration_ms || previous_end == 0)) ||
            token.end_ms > duration_ms) return false;
        previous_end = token.end_ms;
    }
    return true;
}

struct WindowResult {
    DecodeResult decoded;
    SpeechPromptContext prompt;
    std::vector<std::string> reasons;
    bool local_review = false;
};

class NativeSpeakerDiarizer final : public SpeakerDiarizer {
public:
    explicit NativeSpeakerDiarizer(std::filesystem::path model_dir) : model_dir_(std::move(model_dir)) {}

    std::vector<SpeakerTurn> analyze(PcmView samples, std::string& warning,
                                     std::string& model_name, const SpeakerProgressSink& progress) override {
        return diarize(samples, model_dir_, warning, model_name, progress);
    }

    void refine(PcmView samples, std::vector<SpeakerTurn>& turns,
                std::string& warning) override {
        refine_diarization(samples, model_dir_, turns, warning);
    }

private:
    std::filesystem::path model_dir_;
};

void record_review(TranscriptionResult& result, const SpeechWindow& window,
                   const DecodeResult& original, const DecodeResult& candidate,
                   const std::string& guard, bool score_supported, bool selected) {
    // Failed and rejected decodes can contain incomplete UTF-8 token bytes.
    DecodingReview review{window.audio.start_ms, window.audio.end_ms,
        valid_utf8(original.text) ? original.text : std::string{},
        valid_utf8(candidate.text) ? candidate.text : std::string{},
        original.confidence, candidate.confidence, selected, {}};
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
    std::unique_ptr<SpeechDecoder> decoder;
    std::unique_ptr<SpeechDetector> vad;
    std::unique_ptr<SpeakerDiarizer> diarizer;
    std::string language;
    std::string prompt;
    std::filesystem::path model_path;
    bool speakers = true;
    DecoderAdapter adapter;
    DecodingSettings decoding_settings;
};

Transcriber::Transcriber(const std::string& model_path, const std::string& language,
                         const std::string& prompt, DecoderAdapter adapter, bool speakers,
                         std::unique_ptr<SpeechDetector> detector,
                         std::unique_ptr<SpeechDecoder> decoder,
                         std::unique_ptr<SpeakerDiarizer> diarizer)
    : impl_(std::make_unique<Impl>()) {
    impl_->language = language;
    impl_->prompt = prompt;
    impl_->model_path = model_path;
    impl_->speakers = speakers;
    impl_->adapter = std::move(adapter);
    if (speakers) {
        impl_->diarizer = diarizer ? std::move(diarizer)
                                   : std::make_unique<NativeSpeakerDiarizer>(impl_->model_path.parent_path());
    }
    const auto threads = impl_->adapter.device.threads;
    impl_->decoding_settings.threads = std::clamp(threads ? threads : std::thread::hardware_concurrency(), 1u, 8u);
    impl_->decoding_settings.acoustic_timestamps = speakers;
    impl_->decoding_settings.requested_language = language;
    impl_->decoding_settings.vad_threshold = VAD_THRESHOLD;
#ifdef ASR_EXPERIMENT_NO_HISTORY
    impl_->decoding_settings.history_prompt = false;
#endif
    impl_->decoding_settings.backend = asr::inference::name(impl_->adapter.device.backend);
    impl_->decoding_settings.engine = impl_->adapter.engine;
    try {
        impl_->vad = detector ? std::move(detector) : make_whisper_speech_detector(
            impl_->model_path.parent_path() / "ggml-silero-v6.2.0.bin");
    } catch (const std::invalid_argument&) {
        error_message_ = "本地 VAD 模型缺失或损坏，请运行 asr-tool --prepare-models";
        return;
    }
    impl_->decoder = std::move(decoder);
    ready_ = !impl_->decoder || impl_->decoder->is_ready();
    if (!ready_) error_message_ = "无法加载模型: " + model_path;
}

Transcriber::~Transcriber() = default;

asr::inference::Selection Transcriber::device() const { return impl_->adapter.device; }

bool Transcriber::prepare_decoder() {
    if (!ready_ || impl_->decoder) return ready_;
    auto& adapter = impl_->adapter;
    auto& target = adapter.device;
    const auto load = [&] {
        impl_->decoder = adapter.load ? adapter.load(impl_->model_path.string(), target, impl_->speakers) : nullptr;
        return impl_->decoder && impl_->decoder->is_ready();
    };
    ready_ = load();
    if (!ready_ && target.allow_cpu_retry && target.backend != Backend::CPU) {
        impl_->decoder.reset();
        target = {Backend::CPU, 0, "accelerator_load_failed", false, target.threads};
        std::fprintf(stderr, "[WARN] %s: accelerator load failed, retrying on CPU\n", adapter.engine.c_str());
        ready_ = load();
    }
    if (!ready_) error_message_ = "无法加载模型: " + impl_->model_path.string();
    return ready_;
}

TranscriptionResult Transcriber::transcribe(const std::filesystem::path& audio_path,
                                             const CancellationCheck& cancelled,
                                             const TranscriptionProgressSink& progress,
                                             const std::filesystem::path& scratch_directory) {
    try {
        auto result = transcribe_impl({}, &audio_path, cancelled, progress, scratch_directory);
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

TranscriptionResult Transcriber::transcribe_samples(const std::vector<float>& samples,
                                                    const CancellationCheck& cancelled) {
    // Live review already compares against the streaming result. Extra decoding
    // here would perturb the sampler used by the next live utterance.
    return transcribe_impl(samples, nullptr, cancelled, {}, {});
}

TranscriptionResult Transcriber::transcribe_impl(const std::vector<float>& live_samples,
                                                 const std::filesystem::path* audio_path,
                                                 const CancellationCheck& cancelled,
                                                 const TranscriptionProgressSink& progress,
                                                 const std::filesystem::path& scratch_directory) {
    check_cancelled(cancelled);
    const bool offline = audio_path != nullptr;
    std::optional<AudioReader> normalized;
    if (offline) {
        if (progress) progress({TranscriptionPhase::Preparing, 0, 1});
        normalized.emplace(*audio_path, true, cancelled, scratch_directory);
    }
    const size_t sample_count = offline ? normalized->sample_count() : live_samples.size();
    TranscriptionResult result;
    result.model_name = impl_->model_path.stem().string();
    result.decoding_settings = impl_->decoding_settings;
    result.decoding_settings.local_token_selection = offline;
    result.duration_seconds = sample_count / SAMPLE_RATE;
    if (!ready_) {
        return result;
    }
    error_message_.clear();
    if (sample_count > static_cast<size_t>((std::numeric_limits<int>::max)())) {
        error_message_ = "Audio exceeds the VAD sample limit; split the recording before transcription";
        return result;
    }
    std::vector<TimeRange> spans;
    const auto detect = [&](PcmView samples) {
        check_cancelled(cancelled);
        try {
            auto detected = impl_->vad->detect(samples, impl_->decoding_settings.vad_threshold, cancelled);
            spans.insert(spans.end(), detected.begin(), detected.end());
            return true;
        } catch (const OperationCancelled&) {
            throw;
        } catch (const std::exception&) {
            error_message_ = "语音活动检测失败";
            return false;
        }
    };
    std::vector<float> buffered_samples;
    const auto read_pcm = [&](AudioReader& reader, const std::optional<AudioReader::Mapping>& mapping) -> PcmView {
        if (mapping) return mapping->samples();
        reader.read_all_into(buffered_samples, cancelled);
        return buffered_samples;
    };

    std::optional<AudioReader::Mapping> original_mapping;
    PcmView samples = live_samples;
    if (offline) {
        // Leveling can shift VAD decisions in either direction. Keep speech
        // found by either pass and use original PCM for speaker processing.
        {
            const auto mapping = normalized->map_samples(cancelled);
            if (!detect(read_pcm(*normalized, mapping))) return result;
        }
        AudioReader original(*audio_path, false, cancelled, scratch_directory);
        if (original.sample_count() != sample_count) {
            error_message_ = "Audio normalization changed the recording duration";
            return {};
        }
        original_mapping = original.map_samples(cancelled);
        if (original_mapping) std::vector<float>().swap(buffered_samples);
        samples = read_pcm(original, original_mapping);
    }
    if (!detect(samples)) return result;
    check_cancelled(cancelled);
    const auto release_original = [&] {
        original_mapping.reset();
        std::vector<float>().swap(buffered_samples);
    };
    const auto prepare = [&] {
        const bool ok = prepare_decoder();
        const auto& target = impl_->adapter.device;
        result.decoding_settings.selected_backend = asr::inference::name(target.backend);
        result.decoding_settings.selection_reason = target.reason;
        result.decoding_settings.device_index = target.index;
        return ok;
    };
    if (spans.empty()) {
        normalized.reset();
        release_original();
        result.success = prepare();
        check_cancelled(cancelled);
        if (result.success) result.warnings.push_back("未检测到语音");
        return result;
    }
    std::vector<SpeakerTurn> turns;
    if (impl_->speakers) {
        std::string error;
        SpeakerProgressSink speaker_progress;
        if (progress) speaker_progress = [&](std::size_t completed, std::size_t total) {
            if (total > 0 && completed <= total)
                progress({TranscriptionPhase::AnalyzingSpeakers, completed, total});
        };
        try {
            turns = impl_->diarizer->analyze(samples, error, result.speaker_model, speaker_progress);
            if (!valid_speaker_turns(turns, result.duration_seconds * 1000.0)) {
                throw std::runtime_error("Invalid speaker analysis output");
            }
            sort_speaker_turns(turns);
        } catch (const OperationCancelled&) {
            throw;
        } catch (const std::exception&) {
            turns.clear();
            result.speaker_model.clear();
            error = "说话人分析失败，转写将继续";
        }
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
        auto refined = turns;
        try {
            impl_->diarizer->refine(samples, refined, error);
            if (refined.empty() || !valid_speaker_turns(refined, result.duration_seconds * 1000.0)) {
                throw std::runtime_error("Invalid speaker refinement output");
            }
            sort_speaker_turns(refined);
            turns = std::move(refined);
        } catch (const OperationCancelled&) {
            throw;
        } catch (const std::exception&) {
            error = "说话人复核失败，保留原始归属";
        }
        check_cancelled(cancelled);
        result.speaker_turns = turns;
        if (!error.empty()) {
            result.warnings.push_back(error);
            (void)fprintf(stderr, "[WARN] %s\n", error.c_str());
        }
    }
    // Decoding uses only the normalized temporary WAV, one window at a time.
    release_original();
    check_cancelled(cancelled);
    const bool decoder_ready = prepare();
    check_cancelled(cancelled);
    if (!decoder_ready) return result;
    result.language = impl_->language;
    (void)fprintf(stderr, "[INFO] 转写语言: %s（保留原语言）\n", impl_->language.c_str());
    if (impl_->decoder->prompt_truncated(impl_->prompt)) {
        result.warnings.push_back("prompt 超过 160 tokens，仅使用末尾术语；请缩短提示文本");
    }
    std::vector<float> window_samples;
    const auto load_window = [&](const TimeRange& range) -> std::pair<const float*, int> {
        const size_t begin = static_cast<size_t>(range.start_ms * SAMPLE_RATE / 1000.0);
        const size_t end = std::min(sample_count, static_cast<size_t>(range.end_ms * SAMPLE_RATE / 1000.0));
        const auto count = static_cast<int>(end - begin);
        if (!offline) return {live_samples.data() + begin, count};
        normalized->read_range_into(begin, end - begin, window_samples, cancelled);
        return {window_samples.data(), count};
    };
    enum class RetryMode { SameWindow, Fresh, Recover };
    const auto retry_decode = [&](const float* data, int count, const std::string& language,
                                  const SpeechPromptContext& prompt, const DecodingSettings& settings,
                                  RetryMode mode) {
        try {
            if (mode == RetryMode::SameWindow)
                return impl_->decoder->retry_current_window(data, count, language, prompt, settings, cancelled);
            return impl_->decoder->decode(data, count, language, prompt, settings,
                                          settings.retry_beam_size, {}, cancelled);
        } catch (const std::runtime_error& error) {
            check_cancelled(cancelled);
            if (mode == RetryMode::Recover) throw;
            result.warnings.push_back(std::string("片段重试失败，保留原稿: ") + error.what());
            return DecodeResult{};
        }
    };
    if (progress && !windows.empty()) progress({TranscriptionPhase::Transcribing, 0, windows.size()});
    std::string history;
    std::vector<WindowResult> first_pass;
    first_pass.reserve(windows.size());
    double previous_end = -10000.0;
    std::string previous_language;
    for (size_t i = 0; i < windows.size(); ++i) {
        const auto& window = windows[i];
        if (window.audio.start_ms - previous_end > 5000.0) {
            history.clear();
        }
        SpeechPromptContext prompt{history, impl_->prompt};
        const auto [audio, count] = load_window(window.audio);
        const auto& settings = impl_->decoding_settings;
        auto decoded = impl_->decoder->decode(audio, count,
                                              impl_->language, prompt, impl_->decoding_settings,
                                              0, previous_language, cancelled);
        ++result.decoded_windows;
        if (!has_consistent_text(decoded) ||
            !normalize_decoder_timing(decoded, window.audio.end_ms - window.audio.start_ms)) {
            error_message_ = "解码器文本与时间片段不一致，无法生成完整结果";
            return result;
        }
        const auto confident_language = decoded.confident_language;
        bool review = !decoded.success || (decoded.confidence && *decoded.confidence < settings.review_threshold) || decoded.repetitive;
        bool correction_rejected = false;
        bool retry_failed = false;
        const bool local_review = offline && !review && has_weak_token_span(decoded.scores);
        if (review) {
            ++result.retried_windows;
            auto retry_mode = RetryMode::Recover;
            if (decoded.success) retry_mode = offline ? RetryMode::SameWindow : RetryMode::Fresh;
            auto retry = retry_decode(audio, count,
                                      decoded.success ? decoded.language : impl_->language,
                                      prompt, settings, retry_mode);
            const bool consistent = has_consistent_text(retry) &&
                normalize_decoder_timing(retry, window.audio.end_ms - window.audio.start_ms);
            const auto guard = !consistent ? "inconsistent_decode" :
                (decoded.success ? correction_rejection_reason(decoded.text, retry.text) : "");
            const bool safe = guard.empty();
            const bool score_supported =
                retry.confidence && decoded.confidence &&
                *retry.confidence > *decoded.confidence + settings.correction_confidence_gain;
            const bool selected = retry.success && consistent && (!decoded.success ||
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
            review = (decoded.confidence && *decoded.confidence < settings.review_threshold) || decoded.repetitive;
            correction_rejected = retry.success && !safe;
            retry_failed = !retry.success;
        }
        if (!decoded.success) {
            error_message_ = "片段转写失败，未生成完整结果: " + std::to_string(window.audio.start_ms / 1000.0) + "s";
            return result;
        }
        if (!review && !confident_language.empty()) previous_language = confident_language;
        const size_t accepted_begin = result.full_text.size();
        std::vector<std::string> reasons;
        if (decoded.confidence && *decoded.confidence < settings.review_threshold) reasons.push_back("low_asr_confidence");
        if (decoded.repetitive) reasons.push_back("repetition");
        if (correction_rejected) reasons.push_back("correction_rejected");
        if (retry_failed) reasons.push_back("decode_retry_failed");
        append_decoded_window(result, decoded.tokens, window, turns, decoded.confidence,
                               reasons);
        history = review || !settings.history_prompt ? std::string{}
                         : result.full_text.substr(accepted_begin);
        if (i == 0) result.language = decoded.language;
        else if (result.language != decoded.language) result.language = "mixed";
        previous_end = window.audio.end_ms;
        first_pass.push_back({std::move(decoded), std::move(prompt), std::move(reasons), local_review});
        (void)fprintf(stderr, "[INFO] 转写: %zu/%zu (%.0f%%)%s\n", i + 1, windows.size(),
                      window.ownership.end_ms / (result.duration_seconds * 1000.0) * 100.0,
                      review ? " [自动选优完成]" : "");
        if (progress) progress({TranscriptionPhase::Transcribing, i + 1, windows.size()});
    }
    // Beam retries advance Whisper's shared sampler state, even when rejected.
    // Finish the initial transcript first so extra review cannot perturb later windows.
    result.segments.clear();
    result.full_text.clear();
    const auto total_reviews = static_cast<std::size_t>(std::count_if(
        first_pass.begin(), first_pass.end(), [](const auto& saved) { return saved.local_review; }));
    std::size_t completed_reviews = 0;
    if (progress && total_reviews) progress({TranscriptionPhase::Reviewing, 0, total_reviews});
    for (size_t i = 0; i < windows.size(); ++i) {
        check_cancelled(cancelled);
        auto& saved = first_pass[i];
        auto& decoded = saved.decoded;
        const auto& window = windows[i];
        if (saved.local_review) {
            ++result.retried_windows;
            ++result.local_retry_windows;
            const auto [audio, count] = load_window(window.audio);
            const auto& settings = impl_->decoding_settings;
            auto retry = retry_decode(audio, count,
                                      decoded.language, saved.prompt, settings, RetryMode::Fresh);
            const bool consistent = has_consistent_text(retry) &&
                normalize_decoder_timing(retry, window.audio.end_ms - window.audio.start_ms);
            const auto guard = consistent ? correction_rejection_reason(decoded.text, retry.text)
                                          : "inconsistent_decode";
            const bool safe = guard.empty();
            const bool local_support = retry.confidence && decoded.confidence && *retry.confidence >= *decoded.confidence &&
                local_correction_is_supported(decoded.scores, retry.scores);
            const bool score_supported =
                (retry.confidence && decoded.confidence &&
                 *retry.confidence > *decoded.confidence + settings.correction_confidence_gain) || local_support;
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
            } else if (!retry.success) {
                saved.reasons.push_back("decode_retry_failed");
            }
            (void)fprintf(stderr, "[INFO] 自动选优: %zu/%zu\n", i + 1, windows.size());
            if (progress) progress({TranscriptionPhase::Reviewing, ++completed_reviews, total_reviews});
        }
        append_decoded_window(result, decoded.tokens, window, turns, decoded.confidence, saved.reasons);
    }
    std::stable_sort(result.corrections.begin(), result.corrections.end(), [](const auto& a, const auto& b) {
        return a.start_ms < b.start_ms;
    });
    result.success = true;
    return result;
}
