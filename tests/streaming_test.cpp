#include "streaming.hpp"
#include "temporary_directory.hpp"

#include <sherpa-onnx/c-api/c-api.h>

#include <fstream>
#include <iostream>
#include <mutex>
#include <stdexcept>

struct SherpaOnnxOnlineRecognizer {};
struct SherpaOnnxOnlineStream { mutable bool finished = false; };
namespace {
int accepted = 0;
int closed = 0;
int model_loads = 0;
int forced_endpoints = 0;
std::string loaded_encoder;
std::string loaded_modeling_unit;
void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}
template<class Function>
void fails(Function action, const std::string& message) {
    try { action(); }
    catch (const std::exception& error) {
        check(error.what() == message, "wrong failure was propagated");
        return;
    }
    throw std::runtime_error("failure was lost");
}
}

// Enforce the native stream's end-of-input contract without loading model weights.
extern "C" {
const SherpaOnnxOnlineRecognizer* SherpaOnnxCreateOnlineRecognizer(const SherpaOnnxOnlineRecognizerConfig* config) {
    ++model_loads;
    loaded_encoder = config->model_config.transducer.encoder;
    loaded_modeling_unit = config->model_config.modeling_unit;
    return new SherpaOnnxOnlineRecognizer;
}
void SherpaOnnxDestroyOnlineRecognizer(const SherpaOnnxOnlineRecognizer* recognizer) { delete recognizer; }
const SherpaOnnxOnlineStream* SherpaOnnxCreateOnlineStream(const SherpaOnnxOnlineRecognizer*) {
    return new SherpaOnnxOnlineStream;
}
void SherpaOnnxDestroyOnlineStream(const SherpaOnnxOnlineStream* stream) { delete stream; }
void SherpaOnnxOnlineStreamAcceptWaveform(const SherpaOnnxOnlineStream* stream, int32_t, const float*, int32_t) {
    check(stream && !stream->finished, "audio sent after input finished");
    ++accepted;
}
void SherpaOnnxOnlineStreamInputFinished(const SherpaOnnxOnlineStream* stream) {
    check(stream && !stream->finished, "input finished twice");
    stream->finished = true;
    ++closed;
}
int32_t SherpaOnnxIsOnlineStreamReady(const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream*) { return 0; }
void SherpaOnnxDecodeOnlineStream(const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream*) {}
const SherpaOnnxOnlineRecognizerResult* SherpaOnnxGetOnlineStreamResult(
        const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream*) {
    auto* result = new SherpaOnnxOnlineRecognizerResult{};
    result->text = "test";
    return result;
}
void SherpaOnnxDestroyOnlineRecognizerResult(const SherpaOnnxOnlineRecognizerResult* result) { delete result; }
int32_t SherpaOnnxOnlineStreamIsEndpoint(const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream* stream) {
    check(stream != nullptr, "callback destroyed active stream");
    if (forced_endpoints > 0) {
        --forced_endpoints;
        return 1;
    }
    return 0;
}
}

int main() {
    try {
        TemporaryDirectory directory(std::filesystem::temp_directory_path());
        for (const char* name : {"encoder-epoch-99-avg-1.int8.onnx", "decoder-epoch-99-avg-1.onnx",
                                 "joiner-epoch-99-avg-1.int8.onnx", "tokens.txt", "bpe.vocab"}) {
            std::ofstream file(directory.path() / name);
        }
        {
            TemporaryDirectory english(std::filesystem::temp_directory_path());
            for (const char* name : {"encoder-epoch-99-avg-1-chunk-16-left-128.int8.onnx",
                                     "decoder-epoch-99-avg-1-chunk-16-left-128.int8.onnx",
                                     "joiner-epoch-99-avg-1-chunk-16-left-128.int8.onnx",
                                     "tokens.txt", "bpe.vocab"}) {
                std::ofstream file(english.path() / name);
            }
            StreamingModel model(english.path(), "", StreamingModelKind::English);
            check(loaded_encoder.find("chunk-16-left-128.int8.onnx") != std::string::npos &&
                  loaded_modeling_unit == "bpe", "English model must use its own layout and BPE tokenizer");
        }
        const float sample = .1f;
        auto reviewer = [](const auto&) { return LiveReviewResult{"test", true, {}}; };
        {
            std::vector<LiveEvent> events;
            LiveReviewQueue queue(reviewer, [&](const auto& event) { events.push_back(event); });
            StreamingTranscriber stream(directory.path(), "", queue,
                                        [&](const auto& event) { events.push_back(event); });
            const std::vector<float> silence(3200, 0.0f);
            stream.push(silence.data(), silence.size());
            check(events.empty(), "digital silence must not produce streaming text");
            stream.push(&sample, 1);
            stream.finish();
            queue.finish();
            check(events.size() == 3 && events.back().kind == LiveEventKind::Final &&
                  events.back().utterance_id == 1 && events.back().start_sample == 3200 &&
                  events.back().end_sample == 3201,
                  "speech after digital silence must keep its audio clock and be finalized");
        }
        {
            std::vector<LiveEvent> events;
            LiveReviewQueue queue(reviewer, [&](const auto& event) { events.push_back(event); });
            StreamingTranscriber stream(directory.path(), "", queue,
                                        [&](const auto& event) { events.push_back(event); });
            const std::vector<float> silence(3200, 0.0f);
            stream.push(silence.data(), silence.size());
            stream.finish();
            queue.finish();
            check(events.empty(), "a digital-silence-only session must not produce a final");
        }
        {
            std::vector<float> reviewed_audio;
            std::vector<LiveEvent> events;
            LiveReviewQueue queue([&](const auto& audio) {
                reviewed_audio = audio;
                return LiveReviewResult{"test", true, {}};
            }, [&](const auto& event) { events.push_back(event); });
            StreamingTranscriber stream(directory.path(), "", queue,
                                        [&](const auto& event) { events.push_back(event); });
            const std::vector<float> mixed{0.0f, 0.0f, 0.000001f, 0.0f};
            stream.push(mixed.data(), mixed.size());
            stream.finish();
            queue.finish();
            check(reviewed_audio == mixed && events.back().start_sample == 0 &&
                  events.back().end_sample == static_cast<int64_t>(mixed.size()),
                  "a nonzero chunk must be preserved in full, including quiet speech and padding");
        }
        {
            std::mutex mutex;
            std::vector<LiveEvent> finals;
            LiveReviewQueue queue(reviewer, [&](const auto& event) {
                if (event.kind == LiveEventKind::Final) {
                    std::lock_guard<std::mutex> lock(mutex);
                    finals.push_back(event);
                }
            });
            StreamingTranscriber stream(directory.path(), "", queue, [](const auto&) {});
            forced_endpoints = 1;
            stream.push(&sample, 1);
            const std::vector<float> silence(3200, 0.0f);
            stream.push(silence.data(), silence.size());
            stream.push(&sample, 1);
            stream.finish();
            queue.finish();
            check(finals.size() == 2 && finals[0].utterance_id == 1 &&
                  finals[0].start_sample == 0 && finals[0].end_sample == 1 &&
                  finals[1].utterance_id == 2 && finals[1].start_sample == 3201 &&
                  finals[1].end_sample == 3202,
                  "silence between utterances must preserve IDs and audio positions");
        }
        {
            const int previous_closed_streams = closed;
            LiveReviewQueue queue(reviewer, [](const auto&) {});
            StreamingTranscriber stream(directory.path(), "", queue, [](const auto& event) {
                if (event.reason == "endpoint") throw std::runtime_error("output failed");
            });
            stream.push(&sample, 1);
            fails([&] { stream.finish(); }, "output failed");
            const int after_failure = accepted;
            fails([&] { stream.finish(); }, "output failed");
            fails([&] { stream.push(&sample, 1); }, "output failed");
            check(accepted == after_failure && closed == previous_closed_streams + 1,
                  "failure must not reenter native stream");
            queue.finish();
        }
        {
            LiveReviewQueue queue(reviewer, [](const auto&) {});
            queue.finish();
            StreamingTranscriber stream(directory.path(), "", queue, [](const auto&) {});
            stream.push(&sample, 1);
            fails([&] { stream.finish(); }, "Live review input is already closed");
            fails([&] { stream.finish(); }, "Live review input is already closed");
        }
        {
            int finals = 0;
            LiveReviewQueue queue(reviewer, [&](const auto& event) {
                if (event.kind == LiveEventKind::Final) ++finals;
            });
            StreamingTranscriber* current = nullptr;
            StreamingTranscriber stream(directory.path(), "", queue, [&](const auto&) {
                fails([&] { current->finish(); }, "Streaming callbacks must not reenter the transcriber");
                fails([&] { current->push(&sample, 1); }, "Streaming callbacks must not reenter the transcriber");
            });
            current = &stream;
            stream.push(&sample, 1);
            stream.finish();
            stream.finish();
            queue.finish();
            check(finals == 1, "valid stream must still finalize exactly once");
        }
        {
            const int previous_model_loads = model_loads;
            const int previous_closed_streams = closed;
            StreamingModel model(directory.path(), "");
            for (int session = 0; session < 2; ++session) {
                std::vector<LiveEvent> finals;
                LiveReviewQueue queue(reviewer, [&](const auto& event) {
                    if (event.kind == LiveEventKind::Final) finals.push_back(event);
                });
                StreamingTranscriber stream(model, queue, [](const auto&) {});
                stream.push(&sample, 1);
                stream.finish();
                queue.finish();
                check(finals.size() == 1 && finals.front().utterance_id == 1 &&
                      finals.front().revision == 3 && finals.front().start_sample == 0 &&
                      finals.front().end_sample == 1, "a new session must have fresh audio and event identity");
            }
            check(model_loads == previous_model_loads + 1 && closed == previous_closed_streams + 2,
                  "sessions must share model weights and close separate native streams");
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
