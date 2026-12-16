#include "transcriber.hpp"
#include "speech_decoder.hpp"

#include <algorithm>
#include <memory>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

namespace {
class Detector final : public SpeechDetector {
public:
    std::vector<TimeRange> detect(const std::vector<float>&, float, const CancellationCheck&) override {
        return {{0, 1000}};
    }
};

class Decoder final : public SpeechDecoder {
public:
    explicit Decoder(bool repetitive = false, std::optional<double> original = std::nullopt,
                     std::optional<double> candidate = std::nullopt)
        : repetitive_(repetitive), original_(original), candidate_(candidate) {}
    bool is_ready() const override { return true; }
    bool prompt_truncated(const std::string&) const override { return false; }
    SpeechDecodeResult decode(const float*, int, const std::string&, const SpeechPromptContext&,
                              const DecodingSettings&, int, const std::string&,
                              const CancellationCheck&) override {
        ++calls;
        SpeechDecodeResult result;
        result.success = true;
        result.text = calls == 1 ? "hello" : "hullo";
        result.language = "en";
        result.confidence = calls == 1 ? original_ : candidate_;
        result.repetitive = repetitive_ && calls == 1;
        result.tokens = {{result.text, 0, 1000, 0, true}};
        return result;
    }
    int calls = 0;
private:
    bool repetitive_;
    std::optional<double> original_;
    std::optional<double> candidate_;
};
}

int main() {
    auto decoder = std::make_unique<Decoder>();
    auto* observed = decoder.get();
    Transcriber transcriber("fake", "auto", "", Backend::CPU, false,
                            std::make_unique<Detector>(), std::move(decoder));
    if (!transcriber.is_ready()) throw std::runtime_error("Injected decoder must be usable");
    const auto result = transcriber.transcribe_samples(std::vector<float>(16000));
    if (!result.success || result.full_text != "hello" || result.segments.size() != 1 ||
        result.segments[0].confidence || !result.segments[0].needs_review ||
        std::find(result.segments[0].review_reasons.begin(), result.segments[0].review_reasons.end(),
                  "confidence_unavailable") == result.segments[0].review_reasons.end() || observed->calls != 1)
        throw std::runtime_error("Unscored decoder result must remain visible and unscored");

    for (const auto& scores : {std::pair<std::optional<double>, std::optional<double>>{std::nullopt, std::nullopt},
                               {std::nullopt, .99}, {.5, std::nullopt}}) {
        auto retry_decoder = std::make_unique<Decoder>(true, scores.first, scores.second);
        auto* retry_observed = retry_decoder.get();
        Transcriber retry_transcriber("fake", "auto", "", Backend::CPU, false,
                                      std::make_unique<Detector>(), std::move(retry_decoder));
        const auto retried = retry_transcriber.transcribe_samples(std::vector<float>(16000));
        if (!retried.success || retried.full_text != "hello" || retry_observed->calls != 2 ||
            retried.decoding_reviews.size() != 1 || retried.decoding_reviews[0].selected ||
            retried.decoding_reviews[0].original_score != scores.first ||
            retried.decoding_reviews[0].candidate_score != scores.second)
            throw std::runtime_error("Missing scores must not justify replacing a result");
    }
}
