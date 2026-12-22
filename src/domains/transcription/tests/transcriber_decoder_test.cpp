#include "src/domains/transcription/transcriber.hpp"
#include "src/adapters/recognition/whisper/whisper_decoder.hpp"
#include "src/domains/transcripts/text.hpp"
#include "src/domains/transcription/speech_decoder.hpp"
#include "src/domains/meetings/speaker_diarizer.hpp"
#include "src/adapters/platform/temporary_directory.hpp"

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <limits>
#include <memory>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

namespace {
void write_u32(std::ostream& out, uint32_t value) {
    for (int i = 0; i < 4; ++i) out.put(static_cast<char>(value >> (8 * i)));
}

void write_fixture(const std::filesystem::path& path, float value = .25f, bool padded = false) {
    std::ofstream out(path, std::ios::binary);
    out.write("RIFF", 4); write_u32(out, 36 + 16000 * 4 + (padded ? 10 : 0)); out.write("WAVE", 4);
    if (padded) { out.write("JUNK", 4); write_u32(out, 1); out.write("x\0", 2); }
    out.write("fmt ", 4); write_u32(out, 16);
    const char format[16] = {3, 0, 1, 0, char(0x80), char(0x3e), 0, 0,
                             0, char(0xfa), 0, 0, 4, 0, 32, 0};
    out.write(format, sizeof(format));
    out.write("data", 4); write_u32(out, 16000 * 4);
    const std::vector<float> samples(16000, value);
    out.write(reinterpret_cast<const char*>(samples.data()), samples.size() * sizeof(float));
    if (!out) throw std::runtime_error("Cannot create audio fixture");
}

class Detector final : public SpeechDetector {
public:
    std::vector<TimeRange> detect(PcmView, float, const CancellationCheck&) override {
        return {{0, 1000}};
    }
};

class CountingDetector final : public SpeechDetector {
public:
    explicit CountingDetector(int& calls) : calls_(calls) {}
    std::vector<TimeRange> detect(PcmView, float,
                                  const CancellationCheck&) override {
        ++calls_;
        return {{0, 1000}};
    }
private:
    int& calls_;
};

class TrackingDetector final : public SpeechDetector {
public:
    std::vector<TimeRange> detect(PcmView samples, float, const CancellationCheck&) override {
        const float expected = calls_++ == 0 ? .5f : .25f;
        if (samples.size() != 16000 ||
            !std::all_of(samples.data(), samples.data() + samples.size(),
                         [expected](float sample) { return sample == expected; })) {
            throw std::runtime_error("VAD must see normalized and original PCM in order");
        }
        return calls_ == 1 ? std::vector<TimeRange>{} : std::vector<TimeRange>{{0, 1000}};
    }
private:
    int calls_ = 0;
};

class Decoder final : public SpeechDecoder {
public:
    explicit Decoder(bool repetitive = false, std::optional<double> original = std::nullopt,
                     std::optional<double> candidate = std::nullopt, int malformed_call = 0,
                     bool empty = false)
        : repetitive_(repetitive), original_(original), candidate_(candidate),
          malformed_call_(malformed_call), empty_(empty) {}
    bool is_ready() const override { return true; }
    bool prompt_truncated(const std::string&) const override { return false; }
    SpeechDecodeResult decode(const float* samples, int count, const std::string&, const SpeechPromptContext&,
                              const DecodingSettings&, int, const std::string&,
                              const CancellationCheck& cancelled) override {
        ++calls;
        if (normalized_pcm && (count != 16000 ||
            !std::all_of(samples, samples + count, [](float sample) { return sample == .5f; })))
            throw std::runtime_error("Each decode pass must see the complete normalized window");
        if (cancel_during_decode) {
            *cancel_during_decode = true;
            check_cancelled(cancelled);
        }
        if (throw_retry && calls == 2) throw std::runtime_error("decoder unavailable");
        if (cancel_retry && calls == 2) throw OperationCancelled{};
        SpeechDecodeResult result;
        result.success = !(fail_first && calls == 1);
        result.text = empty_ ? "" : (calls == 1 ? "hello" : "hullo");
        if (invalid_utf8_call == calls) result.text = std::string("hello\xe4\xb8", 7);
        result.language = "en";
        result.confidence = calls == 1 ? original_ : candidate_;
        result.repetitive = repetitive_ && calls == 1;
        if (!empty_ && calls != malformed_call_) result.tokens = {{result.text, 0, 1000, 0, true}};
        if (invalid_timing_call == calls && !result.tokens.empty()) {
            result.tokens[0].start_ms = std::numeric_limits<double>::quiet_NaN();
            result.tokens[0].end_ms = std::numeric_limits<double>::quiet_NaN();
        }
        if (collapsed_tail_call == calls) {
            result.tokens = {{calls == 1 ? "hel" : "hul", 0, 1000, 0},
                             {"l", 1000, 1000, 1}, {"o", 1000, 1000, 2}};
            result.text = calls == 1 ? "hello" : "hullo";
        }
        if (split_utf8 && calls == 1) {
            result.text = "你好";
            result.tokens = {{std::string("\xe4\xbd", 2), 0, 500, 0, false},
                             {std::string("\xa0\xe5\xa5\xbd", 4), 500, 1000, 0, false}};
        }
        if (weak_tokens && calls == 1) result.scores = {{"h", .1}, {"e", .1}, {"llo", .1}};
        return result;
    }
    int calls = 0;
    int same_window_retries = 0;
    SpeechDecodeResult retry_current_window(const float* samples, int count, const std::string& language,
                                           const SpeechPromptContext& prompt, const DecodingSettings& settings,
                                           const CancellationCheck& cancelled) override {
        ++same_window_retries;
        return decode(samples, count, language, prompt, settings, settings.retry_beam_size, {}, cancelled);
    }
    bool fail_first = false;
    bool weak_tokens = false;
    bool throw_retry = false;
    bool cancel_retry = false;
    bool* cancel_during_decode = nullptr;
    bool normalized_pcm = false;
    int invalid_utf8_call = 0;
    int invalid_timing_call = 0;
    int collapsed_tail_call = 0;
    bool split_utf8 = false;
private:
    bool repetitive_;
    std::optional<double> original_;
    std::optional<double> candidate_;
    int malformed_call_;
    bool empty_;
};

class Diarizer final : public SpeakerDiarizer {
public:
    explicit Diarizer(bool fail_refine = false, bool fail_analyze = false,
                      std::optional<float> expected_sample = std::nullopt)
        : fail_refine_(fail_refine), fail_analyze_(fail_analyze), expected_sample_(expected_sample) {}
    std::vector<SpeakerTurn> analyze(PcmView samples, std::string& warning,
                                     std::string& model_name, const SpeakerProgressSink& progress) override {
        if (samples.size() != 16000 || (expected_sample_ && samples.data()[0] != *expected_sample_))
            throw std::runtime_error("Wrong speaker input");
        if (fail_analyze_) throw std::runtime_error("analysis failed");
        model_name = "test-speaker-model";
        warning = "test speaker warning";
        if (progress) {
            progress(0, 0);
            progress(9, 8);
            progress(3, 8);
        }
        return {{0, 1000, 0, 0.9}};
    }
    void refine(PcmView samples, std::vector<SpeakerTurn>& turns, std::string&) override {
        if (expected_sample_ && (samples.empty() || samples.data()[0] != *expected_sample_))
            throw std::runtime_error("Wrong speaker refinement input");
        turns[0].speaker = 1;
        if (fail_refine_) throw std::runtime_error("refinement failed");
    }
private:
    bool fail_refine_;
    bool fail_analyze_;
    std::optional<float> expected_sample_;
};

class InvalidDiarizer final : public SpeakerDiarizer {
public:
    InvalidDiarizer(SpeakerTurn invalid, bool during_refinement)
        : invalid_(invalid), during_refinement_(during_refinement) {}
    std::vector<SpeakerTurn> analyze(PcmView, std::string&,
                                     std::string& model_name, const SpeakerProgressSink&) override {
        model_name = "invalid-model";
        return {during_refinement_ ? SpeakerTurn{0, 1000, 0, 0.9} : invalid_};
    }
    void refine(PcmView, std::vector<SpeakerTurn>& turns, std::string&) override {
        turns[0] = invalid_;
    }
private:
    SpeakerTurn invalid_;
    bool during_refinement_;
};

class UnsortedDiarizer final : public SpeakerDiarizer {
public:
    explicit UnsortedDiarizer(bool& received_ordered) : received_ordered_(received_ordered) {}
    std::vector<SpeakerTurn> analyze(PcmView, std::string&,
                                     std::string&, const SpeakerProgressSink&) override {
        return {{500, 1000, 1}, {0, 500, 0}};
    }
    void refine(PcmView, std::vector<SpeakerTurn>& turns, std::string&) override {
        received_ordered_ = turns[0].start_ms == 0 && turns[1].start_ms == 500;
        turns = {{500, 1000, 1}, {0, 500, 0}};
    }
private:
    bool& received_ordered_;
};

class EmptyRefinementDiarizer final : public SpeakerDiarizer {
public:
    std::vector<SpeakerTurn> analyze(PcmView, std::string&, std::string&, const SpeakerProgressSink&) override {
        return {{0, 1000, 0}};
    }
    void refine(PcmView, std::vector<SpeakerTurn>& turns, std::string&) override {
        turns.clear();
    }
};
}

int main(int argc, char** argv) {
    if (argc != 2) throw std::runtime_error("Expected the fake FFmpeg directory");
    const char* old_path = std::getenv("PATH");
#ifdef _WIN32
    const std::string path = std::string(argv[1]) + ";" + (old_path ? old_path : "");
    _putenv_s("PATH", path.c_str());
#else
    const std::string path = std::string(argv[1]) + ":" + (old_path ? old_path : "");
    setenv("PATH", path.c_str(), 1);
#endif
    TemporaryDirectory directory(std::filesystem::temp_directory_path());
    const auto audio = directory.path() / "transcriber.wav";
    write_fixture(audio);
    for (bool padded : {false, true}) {
        const auto dual_pcm = directory.path() / "dual-pcm.wav";
        write_fixture(dual_pcm, .25f, padded);
        write_fixture(directory.path() / "normalized.wav", .5f, padded);
        auto decoder = std::make_unique<Decoder>(false, .9, .9);
        decoder->normalized_pcm = true;
        decoder->weak_tokens = true;
        Transcriber file("fake", "auto", "", {}, true,
                         std::make_unique<TrackingDetector>(), std::move(decoder),
                         std::make_unique<Diarizer>(false, false, .25f));
        const auto result = file.transcribe(dual_pcm);
        if (!result.success || result.full_text != "hello" || result.local_retry_windows != 1 ||
            result.speaker_turns.size() != 1 ||
            result.speaker_turns[0].speaker != 1)
            throw std::runtime_error("Dual VAD, speaker processing and decoding must receive the right PCM");
    }
    {
        int vad_calls = 0;
        Transcriber missing_decoder((directory.path() / "missing-model.bin").string(),
                                    "auto", "", whisper_decoder::adapter({}), false,
                                    std::make_unique<CountingDetector>(vad_calls));
        const auto result = missing_decoder.transcribe(audio);
        if (result.success || vad_calls != 2 || missing_decoder.is_ready() ||
            missing_decoder.error_message().find("missing-model.bin") == std::string::npos)
            throw std::runtime_error("Missing decoder model must fail after both file VAD passes");
    }
    {
        int loads = 0;
        DecoderAdapter adapter{"test-engine", {Backend::CUDA, 2, "accelerator", true},
            [&](const std::string&, const asr::inference::Selection& device, bool) -> std::unique_ptr<SpeechDecoder> {
                ++loads;
                if (loads == 1 && device.backend == Backend::CUDA && device.index == 2) return nullptr;
                if (loads != 2 || device.backend != Backend::CPU) throw std::runtime_error("Wrong retry");
                return std::make_unique<Decoder>();
            }};
        Transcriber automatic("fake", "auto", "", adapter, false, std::make_unique<Detector>());
        if (loads) throw std::runtime_error("Loaded before VAD");
        auto result = automatic.transcribe_samples(std::vector<float>(16000));
        const auto& settings = result.decoding_settings;
        if (!result.success || loads != 2 || settings.backend != "cuda" || settings.selected_backend != "cpu" ||
            settings.selection_reason != "accelerator_load_failed" || settings.engine != "test-engine" ||
            !automatic.prepare_decoder() || loads != 2) throw std::runtime_error("Adapter fallback");
        loads = 0;
        adapter.device.allow_cpu_retry = false;
        Transcriber pinned("fake", "auto", "", adapter, false, std::make_unique<Detector>());
        if (pinned.prepare_decoder() || loads != 1) throw std::runtime_error("Pinned accelerator replaced");
    }
    Transcriber with_diarizer("fake", "auto", "", {}, true,
                              std::make_unique<Detector>(), std::make_unique<Decoder>(),
                              std::make_unique<Diarizer>());
    const auto diarized = with_diarizer.transcribe_samples(std::vector<float>(16000));
    if (!diarized.success || !diarized.speakers_available ||
        diarized.speaker_model != "test-speaker-model" || diarized.speaker_turns.size() != 1 ||
        diarized.speaker_turns[0].speaker != 1 || diarized.segments.empty() ||
        diarized.segments[0].speaker != 1 ||
        std::find(diarized.warnings.begin(), diarized.warnings.end(), "test speaker warning") == diarized.warnings.end())
        throw std::runtime_error("Injected speaker model must drive attribution and preserve warnings");
    std::vector<TranscriptionProgress> speaker_progress;
    const auto speaker_file = with_diarizer.transcribe(audio, {}, [&](const auto& update) {
        speaker_progress.push_back(update);
    });
    const auto speaker_phase = std::find_if(speaker_progress.begin(), speaker_progress.end(), [](const auto& update) {
        return update.phase == TranscriptionPhase::AnalyzingSpeakers;
    });
    if (!speaker_file.success || speaker_phase == speaker_progress.end() ||
        speaker_phase == speaker_progress.begin() || speaker_progress.front().phase != TranscriptionPhase::Preparing ||
        speaker_phase->completed != 3 || speaker_phase->total != 8 ||
        speaker_progress.back().phase != TranscriptionPhase::Transcribing)
        throw std::runtime_error("File progress must report actual speaker counts before decoding");
    Transcriber failed_refinement("fake", "auto", "", {}, true,
                                 std::make_unique<Detector>(), std::make_unique<Decoder>(),
                                 std::make_unique<Diarizer>(true));
    const auto refinement_result = failed_refinement.transcribe_samples(std::vector<float>(16000));
    if (!refinement_result.success || refinement_result.speaker_turns.size() != 1 ||
        refinement_result.speaker_turns[0].speaker != 0 || refinement_result.warnings.size() < 2)
        throw std::runtime_error("Failed refinement must retain original speaker turns and warn");
    Transcriber failed_analysis("fake", "auto", "", {}, true,
                               std::make_unique<Detector>(), std::make_unique<Decoder>(),
                               std::make_unique<Diarizer>(false, true));
    const auto analysis_result = failed_analysis.transcribe_samples(std::vector<float>(16000));
    if (!analysis_result.success || analysis_result.speakers_available ||
        analysis_result.full_text != "hello" || analysis_result.warnings.empty())
        throw std::runtime_error("Failed speaker analysis must preserve transcription and warn");
    const std::vector<SpeakerTurn> invalid_turns = {
        {std::numeric_limits<double>::quiet_NaN(), 500, 0, 0.9},
        {0, std::numeric_limits<double>::infinity(), 0, 0.9},
        {-1, 500, 0, 0.9}, {500, 500, 0, 0.9}, {0, 1001, 0, 0.9},
        {0, 500, -2, 0.9}, {0, 500, 0, std::numeric_limits<double>::quiet_NaN()}
    };
    for (const auto& invalid : invalid_turns) {
        for (const bool during_refinement : {false, true}) {
            Transcriber transcriber("fake", "auto", "", {}, true,
                                    std::make_unique<Detector>(), std::make_unique<Decoder>(),
                                    std::make_unique<InvalidDiarizer>(invalid, during_refinement));
            const auto result = transcriber.transcribe_samples(std::vector<float>(16000));
            if (!result.success || result.full_text != "hello" || result.warnings.empty() ||
                result.speakers_available != during_refinement ||
                (during_refinement && (result.speaker_turns.size() != 1 ||
                                       result.speaker_turns[0].speaker != 0)) ||
                (!during_refinement && (!result.speaker_turns.empty() || !result.speaker_model.empty())))
                throw std::runtime_error("Invalid speaker turns must preserve transcription and valid attribution");
        }
    }
    bool refinement_received_ordered = false;
    Transcriber unordered("fake", "auto", "", {}, true,
                         std::make_unique<Detector>(), std::make_unique<Decoder>(),
                         std::make_unique<UnsortedDiarizer>(refinement_received_ordered));
    const auto ordered = unordered.transcribe_samples(std::vector<float>(16000));
    if (!ordered.success || !refinement_received_ordered || ordered.speaker_turns.size() != 2 ||
        ordered.speaker_turns[0].start_ms != 0 || ordered.speaker_turns[1].start_ms != 500)
        throw std::runtime_error("Speaker turns must be ordered after adapter analysis and refinement");
    Transcriber empty_refinement("fake", "auto", "", {}, true,
                                std::make_unique<Detector>(), std::make_unique<Decoder>(),
                                std::make_unique<EmptyRefinementDiarizer>());
    const auto preserved = empty_refinement.transcribe_samples(std::vector<float>(16000));
    if (!preserved.success || !preserved.speakers_available || preserved.speaker_turns.size() != 1 ||
        preserved.warnings.empty())
        throw std::runtime_error("Empty refinement must retain the original speaker turns and warn");
    auto untimed_decoder = std::make_unique<Decoder>();
    untimed_decoder->invalid_timing_call = 1;
    Transcriber untimed("fake", "auto", "", {}, false,
                       std::make_unique<Detector>(), std::move(untimed_decoder));
    const auto repaired = untimed.transcribe_samples(std::vector<float>(16000));
    if (!repaired.success || repaired.full_text != "hello" || repaired.segments.size() != 1 ||
        repaired.segments[0].start_ms != 0 || repaired.segments[0].end_ms != 1000 ||
        std::find(repaired.segments[0].review_reasons.begin(), repaired.segments[0].review_reasons.end(),
                  "timing_approximate") == repaired.segments[0].review_reasons.end())
        throw std::runtime_error("Invalid adapter timing must retain text with approximate timing");
    auto broken_timing_decoder = std::make_unique<Decoder>();
    broken_timing_decoder->collapsed_tail_call = 1;
    Transcriber broken_timing("fake", "auto", "", {}, false,
                             std::make_unique<Detector>(), std::move(broken_timing_decoder));
    const auto tail_timing = broken_timing.transcribe_samples(std::vector<float>(16000));
    if (!tail_timing.success || tail_timing.full_text != "hello" || tail_timing.segments.empty() ||
        !tail_timing.segments.back().needs_review || tail_timing.segments.back().end_ms != 1000)
        throw std::runtime_error("Collapsed tail must retain text and mark approximate timing");
    auto retry_timing_decoder = std::make_unique<Decoder>(true, 0.2, 0.9);
    retry_timing_decoder->collapsed_tail_call = 2;
    Transcriber retry_timing("fake", "auto", "", {}, false,
                            std::make_unique<Detector>(), std::move(retry_timing_decoder));
    const auto retained = retry_timing.transcribe_samples(std::vector<float>(16000));
    if (!retained.success || retained.full_text != "hullo" || retained.decoding_reviews.empty() ||
        !retained.decoding_reviews[0].selected || retained.segments.empty() ||
        !retained.segments.back().needs_review)
        throw std::runtime_error("Collapsed retry tail must preserve the selected transcript");
    auto decoder = std::make_unique<Decoder>();
    auto* observed = decoder.get();
    Transcriber transcriber("fake", "auto", "", {}, false,
                            std::make_unique<Detector>(), std::move(decoder));
    if (!transcriber.is_ready()) throw std::runtime_error("Injected decoder must be usable");
    bool cancel_live = false;
    observed->cancel_during_decode = &cancel_live;
    bool live_cancelled = false;
    try {
        transcriber.transcribe_samples(std::vector<float>(16000), [&] { return cancel_live; });
    } catch (const OperationCancelled&) {
        live_cancelled = true;
    }
    if (!live_cancelled) throw std::runtime_error("Live decoder must receive cancellation");
    observed->cancel_during_decode = nullptr;
    observed->calls = 0;
    const auto result = transcriber.transcribe_samples(std::vector<float>(16000));
    if (!result.success || result.full_text != "hello" || result.segments.size() != 1 ||
        result.segments[0].confidence || !result.segments[0].needs_review ||
        std::find(result.segments[0].review_reasons.begin(), result.segments[0].review_reasons.end(),
                  "confidence_unavailable") == result.segments[0].review_reasons.end() || observed->calls != 1)
        throw std::runtime_error("Unscored decoder result must remain visible and unscored");

    auto malformed_decoder = std::make_unique<Decoder>(false, std::nullopt, std::nullopt, 1);
    Transcriber malformed("fake", "auto", "", {}, false,
                          std::make_unique<Detector>(), std::move(malformed_decoder));
    const auto incomplete = malformed.transcribe_samples(std::vector<float>(16000));
    if (incomplete.success || malformed.error_message().empty())
        throw std::runtime_error("Text without timed tokens must fail instead of disappearing");

    auto invalid_decoder = std::make_unique<Decoder>();
    invalid_decoder->invalid_utf8_call = 1;
    Transcriber invalid("fake", "auto", "", {}, false,
                        std::make_unique<Detector>(), std::move(invalid_decoder));
    const auto invalid_result = invalid.transcribe_samples(std::vector<float>(16000));
    if (invalid_result.success || invalid.error_message().empty())
        throw std::runtime_error("An incomplete UTF-8 result must fail instead of losing text");

    auto split_decoder = std::make_unique<Decoder>();
    split_decoder->split_utf8 = true;
    Transcriber split("fake", "auto", "", {}, false,
                      std::make_unique<Detector>(), std::move(split_decoder));
    const auto split_result = split.transcribe_samples(std::vector<float>(16000));
    if (!split_result.success || split_result.full_text != "你好")
        throw std::runtime_error("UTF-8 split across tokens must remain supported");

    for (const auto& bytes : {std::string("\xc0\x80", 2), std::string("\xed\xa0\x80", 3),
                              std::string("\xf4\x90\x80\x80", 4)}) {
        if (valid_utf8(bytes)) throw std::runtime_error("Invalid UTF-8 scalar value was accepted");
    }

    auto malformed_retry = std::make_unique<Decoder>(true, .5, .9, 2);
    Transcriber retry_failure("fake", "auto", "", {}, false,
                              std::make_unique<Detector>(), std::move(malformed_retry));
    const auto incomplete_retry = retry_failure.transcribe_samples(std::vector<float>(16000));
    if (!incomplete_retry.success || incomplete_retry.full_text != "hello" ||
        incomplete_retry.decoding_reviews.size() != 1 || incomplete_retry.decoding_reviews[0].selected ||
        std::find(incomplete_retry.decoding_reviews[0].rejection_reasons.begin(),
                  incomplete_retry.decoding_reviews[0].rejection_reasons.end(), "inconsistent_decode") ==
            incomplete_retry.decoding_reviews[0].rejection_reasons.end() ||
        incomplete_retry.segments.size() != 1 || !incomplete_retry.segments[0].needs_review)
        throw std::runtime_error("An inconsistent retry must preserve and flag the original result");

    auto invalid_retry_decoder = std::make_unique<Decoder>(true, .5, .9);
    invalid_retry_decoder->invalid_utf8_call = 2;
    Transcriber invalid_retry("fake", "auto", "", {}, false,
                              std::make_unique<Detector>(), std::move(invalid_retry_decoder));
    const auto invalid_retry_result = invalid_retry.transcribe(audio);
    if (!invalid_retry_result.success || invalid_retry_result.full_text != "hello" ||
        invalid_retry_result.decoding_reviews.size() != 1 || invalid_retry_result.decoding_reviews[0].selected ||
        invalid_retry_result.segments.empty() || !invalid_retry_result.segments[0].needs_review)
        throw std::runtime_error("Invalid UTF-8 in a retry must preserve and flag the original transcript");
    if (invalid_retry_result.decoding_reviews[0].original_text != "hello" ||
        !invalid_retry_result.decoding_reviews[0].candidate_text.empty())
        throw std::runtime_error("A rejected malformed candidate must not escape into transcript diagnostics");

    auto invalid_local_decoder = std::make_unique<Decoder>(false, .9, .99);
    invalid_local_decoder->weak_tokens = true;
    invalid_local_decoder->invalid_utf8_call = 2;
    Transcriber invalid_local("fake", "auto", "", {}, false,
                              std::make_unique<Detector>(), std::move(invalid_local_decoder));
    const auto invalid_local_result = invalid_local.transcribe(audio);
    if (!invalid_local_result.success || invalid_local_result.full_text != "hello" ||
        invalid_local_result.local_retry_windows != 1 || invalid_local_result.decoding_reviews.size() != 1 ||
        invalid_local_result.decoding_reviews[0].selected ||
        !invalid_local_result.decoding_reviews[0].candidate_text.empty())
        throw std::runtime_error("Deferred review must also omit malformed text from the transcript");

    auto invalid_first_decoder = std::make_unique<Decoder>(false, .5, .9);
    invalid_first_decoder->fail_first = true;
    invalid_first_decoder->invalid_utf8_call = 1;
    Transcriber invalid_first("fake", "auto", "", {}, false,
                              std::make_unique<Detector>(), std::move(invalid_first_decoder));
    const auto recovered_utf8 = invalid_first.transcribe(audio);
    if (!recovered_utf8.success || recovered_utf8.full_text != "hullo" ||
        recovered_utf8.decoding_reviews.size() != 1 || !recovered_utf8.decoding_reviews[0].selected ||
        !recovered_utf8.decoding_reviews[0].original_text.empty() ||
        recovered_utf8.decoding_reviews[0].candidate_text != "hullo")
        throw std::runtime_error("Recovery must omit malformed text from the failed first decode");

    auto throwing = std::make_unique<Decoder>(true, .5, .9);
    throwing->throw_retry = true;
    Transcriber retry_error("fake", "auto", "", {}, false,
                            std::make_unique<Detector>(), std::move(throwing));
    const auto fallback = retry_error.transcribe(audio);
    if (!fallback.success || fallback.full_text != "hello" || fallback.decoding_reviews.size() != 1 ||
        fallback.decoding_reviews[0].rejection_reasons != std::vector<std::string>{"decode_failed"} ||
        fallback.segments.empty() || !fallback.segments[0].needs_review || fallback.warnings.empty())
        throw std::runtime_error("A retry exception must preserve and flag the original transcript");

    auto cancelled_decoder = std::make_unique<Decoder>(true, .5, .9);
    auto* cancelled_observed = cancelled_decoder.get();
    cancelled_decoder->cancel_retry = true;
    Transcriber cancelled("fake", "auto", "", {}, false,
                          std::make_unique<Detector>(), std::move(cancelled_decoder));
    bool cancellation_propagated = false;
    try { (void)cancelled.transcribe(audio); }
    catch (const OperationCancelled&) { cancellation_propagated = true; }
    if (!cancellation_propagated || cancelled_observed->same_window_retries != 1)
        throw std::runtime_error("Cancellation must propagate during an immediate same-window retry");

    auto local_throwing = std::make_unique<Decoder>(false, .9, .99);
    auto* local_observed = local_throwing.get();
    local_throwing->weak_tokens = true;
    local_throwing->throw_retry = true;
    Transcriber local_retry_error("fake", "auto", "", {}, false,
                                  std::make_unique<Detector>(), std::move(local_throwing));
    const auto local_fallback = local_retry_error.transcribe(audio);
    if (local_observed->same_window_retries != 0 || !local_fallback.success || local_fallback.full_text != "hello" ||
        local_fallback.local_retry_windows != 1 || local_fallback.decoding_reviews.size() != 1 ||
        local_fallback.decoding_reviews[0].rejection_reasons != std::vector<std::string>{"decode_failed"} ||
        local_fallback.segments.size() != 1 || !local_fallback.segments[0].needs_review ||
        std::find(local_fallback.segments[0].review_reasons.begin(), local_fallback.segments[0].review_reasons.end(),
                  "decode_retry_failed") == local_fallback.segments[0].review_reasons.end() ||
        local_fallback.warnings.empty())
        throw std::runtime_error("A local retry exception must preserve and flag the original transcript");

    auto failed_throwing = std::make_unique<Decoder>();
    auto* failed_observed = failed_throwing.get();
    failed_throwing->fail_first = true;
    failed_throwing->throw_retry = true;
    Transcriber failed_retry("fake", "auto", "", {}, false,
                             std::make_unique<Detector>(), std::move(failed_throwing));
    const auto failed_result = failed_retry.transcribe(audio);
    if (failed_observed->same_window_retries != 0 || failed_result.success ||
        failed_retry.error_message().find("decoder unavailable") == std::string::npos)
        throw std::runtime_error("A retry exception without an original must fail the transcription");

    auto no_original = std::make_unique<Decoder>(false, std::nullopt, .9, 2);
    no_original->fail_first = true;
    Transcriber failed("fake", "auto", "", {}, false,
                       std::make_unique<Detector>(), std::move(no_original));
    const auto no_complete_result = failed.transcribe_samples(std::vector<float>(16000));
    if (no_complete_result.success || failed.error_message().empty())
        throw std::runtime_error("An inconsistent retry cannot replace a failed initial decode");

    auto recoverable = std::make_unique<Decoder>(false, std::nullopt, .9);
    recoverable->fail_first = true;
    Transcriber recovered("fake", "auto", "", {}, false,
                          std::make_unique<Detector>(), std::move(recoverable));
    const auto recovered_result = recovered.transcribe_samples(std::vector<float>(16000));
    if (!recovered_result.success || recovered_result.full_text != "hullo" ||
        recovered_result.decoding_reviews.size() != 1 || !recovered_result.decoding_reviews[0].selected)
        throw std::runtime_error("A complete retry must recover a failed initial decode");

    auto empty_decoder = std::make_unique<Decoder>(false, std::nullopt, std::nullopt, 0, true);
    Transcriber empty("fake", "auto", "", {}, false,
                      std::make_unique<Detector>(), std::move(empty_decoder));
    const auto silence = empty.transcribe_samples(std::vector<float>(16000));
    if (!silence.success || !silence.full_text.empty())
        throw std::runtime_error("An empty successful decode must remain valid");

    {
        auto local_decoder = std::make_unique<Decoder>(false, .9, .99, 2);
        local_decoder->weak_tokens = true;
        Transcriber local("fake", "auto", "", {}, false,
                          std::make_unique<Detector>(), std::move(local_decoder));
        std::vector<TranscriptionProgress> progress;
        const auto local_result = local.transcribe(audio, {}, [&](const TranscriptionProgress& item) {
            progress.push_back(item);
        });
        if (progress.size() != 5 ||
            progress[0].phase != TranscriptionPhase::Preparing || progress[0].completed != 0 ||
            progress[1].phase != TranscriptionPhase::Transcribing || progress[1].completed != 0 ||
            progress[2].phase != TranscriptionPhase::Transcribing || progress[2].completed != 1 ||
            progress[3].phase != TranscriptionPhase::Reviewing || progress[3].completed != 0 ||
            progress[4].phase != TranscriptionPhase::Reviewing || progress[4].completed != 1 ||
            std::any_of(progress.begin(), progress.end(), [](const auto& item) { return item.total != 1; }))
            throw std::runtime_error("File progress must report preparation, decoding and review");
        if (!local_result.success || local_result.full_text != "hello" ||
            local_result.local_retry_windows != 1 || local_result.decoding_reviews.size() != 1 ||
            local_result.decoding_reviews[0].selected ||
            std::find(local_result.decoding_reviews[0].rejection_reasons.begin(),
                      local_result.decoding_reviews[0].rejection_reasons.end(), "inconsistent_decode") ==
                local_result.decoding_reviews[0].rejection_reasons.end() ||
            local_result.segments.size() != 1 || !local_result.segments[0].needs_review)
            throw std::runtime_error("An inconsistent local retry must preserve and flag the original result");
    }

    for (const auto& scores : {std::pair<std::optional<double>, std::optional<double>>{std::nullopt, std::nullopt},
                               {std::nullopt, .99}, {.5, std::nullopt}}) {
        auto retry_decoder = std::make_unique<Decoder>(true, scores.first, scores.second);
        auto* retry_observed = retry_decoder.get();
        Transcriber retry_transcriber("fake", "auto", "", {}, false,
                                      std::make_unique<Detector>(), std::move(retry_decoder));
        const auto retried = retry_transcriber.transcribe_samples(std::vector<float>(16000));
        if (!retried.success || retried.full_text != "hello" || retry_observed->calls != 2 ||
            retry_observed->same_window_retries != 0 ||
            retried.decoding_reviews.size() != 1 || retried.decoding_reviews[0].selected ||
            retried.decoding_reviews[0].original_score != scores.first ||
            retried.decoding_reviews[0].candidate_score != scores.second)
            throw std::runtime_error("Missing scores must not justify replacing a result");
    }
}
