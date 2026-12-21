#include "src/adapters/recognition/whisper/whisper_decoder.hpp"

#include <whisper.h>

#include <stdexcept>

namespace {
bool cancelled = false;
bool cancel_in_mel = false;
bool cancel_in_detection = false;
int mel_status = 0;
int detection_calls = 0;
int detection_status = -1;
int full_calls = 0;
int reuse_calls = 0;
int retry_calls = 0;
}

extern "C" int test_whisper_pcm_to_mel(whisper_context*, const float*, int, int) {
    if (cancel_in_mel) cancelled = true;
    return mel_status;
}

extern "C" int test_whisper_lang_auto_detect(whisper_context*, int, int, float* probabilities) {
    ++detection_calls;
    if (cancel_in_detection) cancelled = true;
    if (detection_status >= 0) probabilities[detection_status] = .9f;
    return detection_status;
}

extern "C" int test_whisper_full(whisper_context*, whisper_full_params, const float*, int) {
    ++full_calls;
    return -6;
}

extern "C" int test_whisper_full_reuse_language_encoder(whisper_context*, whisper_full_params,
                                                        const float*, int) {
    ++reuse_calls;
    return -6;
}

extern "C" int test_whisper_full_retry_current_window(whisper_context*, whisper_full_params params,
                                                     const float*, int) {
    ++retry_calls;
    if (params.strategy != WHISPER_SAMPLING_BEAM_SEARCH || params.beam_search.beam_size != 5)
        throw std::runtime_error("A same-window retry must use the configured beam search");
    cancelled = true;
    return -6;
}

int main() {
    whisper_decoder::Decoder decoder("", Backend::CPU, false);
    const float sample = 0;
    auto decode = [&] {
        return decoder.decode(&sample, 1, "auto", {}, {}, 0, "", [] { return cancelled; });
    };
    auto expect_cancelled = [&] {
        try {
            (void)decode();
        } catch (const OperationCancelled&) {
            return;
        }
        throw std::runtime_error("Cancellation must propagate from language preparation");
    };

    cancel_in_mel = true;
    expect_cancelled();
    if (detection_calls != 0)
        throw std::runtime_error("Cancellation during mel must skip language detection");

    cancelled = false;
    mel_status = -1;
    expect_cancelled();
    if (detection_calls != 0)
        throw std::runtime_error("Failed mel must skip language detection");

    cancelled = false;
    cancel_in_mel = false;
    cancel_in_detection = true;
    mel_status = 0;
    expect_cancelled();
    if (detection_calls != 1)
        throw std::runtime_error("Language detection should have run once");

    cancelled = false;
    detection_status = 0;
    expect_cancelled();
    if (detection_calls != 2)
        throw std::runtime_error("Successful language detection should propagate cancellation");

    cancelled = false;
    cancel_in_detection = false;
    detection_status = -1;
    if (decode().success)
        throw std::runtime_error("Language detection failure must remain a failure");
    mel_status = -1;
    if (decode().success || detection_calls != 3)
        throw std::runtime_error("Mel failure must skip language detection and remain a failure");

    if (full_calls || reuse_calls)
        throw std::runtime_error("Cancelled or failed language preparation must skip transcription");
    mel_status = 0;
    detection_status = 0;
    if (decode().success) throw std::runtime_error("Decoder failure must remain a failure");
#if defined(__APPLE__) && defined(__aarch64__)
    if (reuse_calls != 1 || full_calls != 0)
        throw std::runtime_error("Automatic language selection must reuse the prepared encoding on Apple Silicon");
#endif
    const int previous_reuse_calls = reuse_calls;
    const int previous_full_calls = full_calls;
    const int previous_detection_calls = detection_calls;
    (void)decoder.decode(&sample, 1, "en", {}, {}, 0, "", {});
    if (reuse_calls != previous_reuse_calls || full_calls != previous_full_calls + 1 ||
        detection_calls != previous_detection_calls)
        throw std::runtime_error("Explicit language selection must use the regular transcription path");

#if defined(__APPLE__) && defined(__aarch64__)
    bool retry_cancelled = false;
    try {
        (void)decoder.retry_current_window(&sample, 1, "en", {}, {}, [] { return cancelled; });
    } catch (const OperationCancelled&) {
        retry_cancelled = true;
    }
    if (!retry_cancelled || retry_calls != 1 || full_calls != previous_full_calls + 1)
        throw std::runtime_error("Cancellation must propagate from the Apple Silicon retry path");
#endif
}
