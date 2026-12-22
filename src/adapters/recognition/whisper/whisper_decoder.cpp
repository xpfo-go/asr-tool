#include "src/adapters/recognition/whisper/whisper_decoder.hpp"

#include <whisper.h>

#include <algorithm>
#include <cmath>
#include <filesystem>

#if defined(__APPLE__) && defined(__aarch64__)
extern "C" int asr_whisper_full_reuse_language_encoder(whisper_context*, whisper_full_params, const float*, int);
extern "C" int asr_whisper_full_retry_current_window(whisper_context*, whisper_full_params, const float*, int);
#endif

namespace {
constexpr double SAMPLE_RATE = 16000.0;
}

namespace whisper_decoder {

DecoderAdapter adapter(asr::inference::Selection device) {
    return {"whisper.cpp", std::move(device),
            [](const std::string& path, const asr::inference::Selection& target, bool timestamps) {
                return std::make_unique<Decoder>(path, target.backend, timestamps, target.index);
            }};
}

Decoder::Decoder(const std::string& model_path, Backend backend, bool acoustic_timestamps, int index) {
    auto params = whisper_context_default_params();
    params.gpu_device = index;
    params.use_gpu = backend != Backend::CPU;
    if (acoustic_timestamps) {
        params.flash_attn = false;
        params.dtw_token_timestamps = true;
        params.dtw_aheads_preset = std::filesystem::path(model_path).filename().string().find("turbo") != std::string::npos
            ? WHISPER_AHEADS_LARGE_V3_TURBO : WHISPER_AHEADS_LARGE_V3;
    }
    ctx_ = whisper_init_from_file_with_params(model_path.c_str(), params);
}

Decoder::~Decoder() {
    if (ctx_) whisper_free(ctx_);
}

std::vector<int32_t> Decoder::tokenize(const std::string& text) const {
    auto* ctx = ctx_;
    if (text.empty()) {
        return {};
    }
    std::vector<whisper_token> tokens(512);
    int n = whisper_tokenize(ctx, text.c_str(), tokens.data(), static_cast<int>(tokens.size()));
    if (n < 0) {
        tokens.resize(-n);
        n = whisper_tokenize(ctx, text.c_str(), tokens.data(), static_cast<int>(tokens.size()));
    }
    if (n < 0) {
        return {};
    }
    tokens.resize(n);
    return tokens;
}

bool Decoder::prompt_truncated(const std::string& text) const {
    return tokenize(text).size() > 160;
}

DecodeResult Decoder::decode(const float* samples, int count, const std::string& language,
                             const PromptContext& prompt, const DecodingSettings& settings,
                             int beam_size, const std::string& previous_language,
                             const CancellationCheck& cancelled) {
    return decode_window(samples, count, language, prompt, settings, beam_size, previous_language, cancelled, false);
}

DecodeResult Decoder::retry_current_window(const float* samples, int count, const std::string& language,
                                           const PromptContext& prompt, const DecodingSettings& settings,
                                           const CancellationCheck& cancelled) {
    return decode_window(samples, count, language, prompt, settings, settings.retry_beam_size, {}, cancelled, true);
}

DecodeResult Decoder::decode_window(const float* samples, int count, const std::string& language,
                                    const PromptContext& prompt, const DecodingSettings& settings,
                                    int beam_size, const std::string& previous_language,
                                    const CancellationCheck& cancelled, [[maybe_unused]] bool retry_current) {
    auto* ctx = ctx_;
    check_cancelled(cancelled);
    DecodeResult result;
    result.confidence = 0.0;
    auto params = whisper_full_default_params(beam_size > 0 ? WHISPER_SAMPLING_BEAM_SEARCH
                                                           : WHISPER_SAMPLING_GREEDY);
    params.language = language.c_str();
    params.n_threads = settings.threads;
    std::string selected_language = language;
    if (language == "auto") {
        const int mel_status = whisper_pcm_to_mel(ctx, samples, count, params.n_threads);
        check_cancelled(cancelled);
        if (mel_status != 0) return result;
        std::vector<float> probabilities(whisper_lang_max_id() + 1, 0.0f);
        const int detected = whisper_lang_auto_detect(ctx, 0, params.n_threads, probabilities.data());
        check_cancelled(cancelled);
        if (detected < 0) return result;
        const int previous_id = previous_language.empty() ? -1 : whisper_lang_id(previous_language.c_str());
        const int selected = choose_language(probabilities, previous_id);
        selected_language = whisper_lang_str(selected);
        if (probabilities[detected] >= .8f) result.confident_language = whisper_lang_str(detected);
        params.language = selected_language.c_str();
    }
    params.no_context = true;
    params.translate = false;
    params.suppress_nst = true;
    params.print_special = false;
    params.print_progress = false;
    params.print_realtime = false;
    params.print_timestamps = false;
    params.token_timestamps = true;
    auto history = tokenize(prompt.history);
    if (history.size() > 64) history.erase(history.begin(), history.end() - 64);
    auto terms = tokenize(prompt.terms);
    if (terms.size() > 160) terms.erase(terms.begin(), terms.end() - 160);
    history.insert(history.end(), terms.begin(), terms.end());
    params.prompt_tokens = history.data();
    params.prompt_n_tokens = static_cast<int>(history.size());
    params.beam_search.beam_size = beam_size > 0 ? beam_size : 5;
    params.abort_callback = [](void* context) noexcept {
        const auto& check = *static_cast<const CancellationCheck*>(context);
        return check && check();
    };
    params.abort_callback_user_data = const_cast<CancellationCheck*>(&cancelled);
    check_cancelled(cancelled);
#if defined(__APPLE__) && defined(__aarch64__)
    auto decode_full = whisper_full;
    if (language == "auto") decode_full = asr_whisper_full_reuse_language_encoder;
    else if (retry_current) decode_full = asr_whisper_full_retry_current_window;
    const int status = decode_full(ctx, params, samples, count);
#else
    const int status = whisper_full(ctx, params, samples, count);
#endif
    check_cancelled(cancelled);
    if (status != 0) {
        return result;
    }
    const char* detected = whisper_lang_str(whisper_full_lang_id(ctx));
    result.language = detected ? detected : language;
    double logprob = 0.0;
    std::vector<whisper_token> ids;
    for (int i = 0; i < whisper_full_n_segments(ctx); ++i) {
        const double start = whisper_full_get_segment_t0(ctx, i) * 10.0;
        const double end = std::min(whisper_full_get_segment_t1(ctx, i) * 10.0,
                                    count / SAMPLE_RATE * 1000.0);
        const int n = whisper_full_n_tokens(ctx, i);
        double previous = start;
        std::vector<TimedText> segment_tokens;
        std::vector<double> acoustic_times;
        for (int j = 0; j < n; ++j) {
            const auto data = whisper_full_get_token_data(ctx, i, j);
            if (data.id >= whisper_token_eot(ctx)) {
                continue;
            }
            const char* raw = whisper_full_get_token_text(ctx, i, j);
            if (!raw || !raw[0]) {
                continue;
            }
            const double t0 = data.t0 >= 0 ? data.t0 * 10.0 : start;
            const double t1 = data.t1 >= 0 ? data.t1 * 10.0 : end;
            const double token_start = std::clamp(t0, previous, std::max(previous, end));
            const double token_end = std::clamp(t1, token_start, std::max(token_start, end));
            previous = token_start;
            segment_tokens.push_back({raw, token_start, token_end, i});
            result.scores.push_back({raw, data.p});
            acoustic_times.push_back(data.t_dtw * 10.0);
            result.text += raw;
            ids.push_back(data.id);
            logprob += std::log(std::max(1e-8, static_cast<double>(data.p)));
        }
        const double duration = count / SAMPLE_RATE * 1000.0;
        if (settings.acoustic_timestamps)
            align_token_timestamps(segment_tokens, acoustic_times, end, duration);
        result.tokens.insert(result.tokens.end(), segment_tokens.begin(), segment_tokens.end());
    }
    repair_token_timestamps(result.tokens, count / SAMPLE_RATE * 1000.0);
    if (!ids.empty()) {
        result.confidence = std::exp(logprob / ids.size());
    }
    result.repetition = repetition_ratio(ids);
    result.repetitive = ids.size() >= 16 && result.repetition > 0.5;
    result.success = true;
    return result;
}


}  // namespace whisper_decoder
