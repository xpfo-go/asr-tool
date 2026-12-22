#include "src/adapters/recognition/zipformer/streaming.hpp"
#include "src/adapters/platform/temporary_directory.hpp"

#include <sherpa-onnx/c-api/c-api.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <mutex>
#include <stdexcept>

struct SherpaOnnxOnlineRecognizer {};
struct SherpaOnnxOnlineStream {
    mutable bool finished = false;
    mutable int pending = 0;
    mutable bool decoded = false;
};
namespace {
int accepted = 0;
std::vector<float> preview_input;
int closed = 0;
int model_loads = 0;
float trailing_silence = 0;
int forced_endpoints = 0;
bool simulate_chunks = false;
int chunk_samples = 5120;
int lookahead_samples = 1280;
bool blank_result = false;
bool native_endpoints = true;
const char* first_piece = nullptr;
int resets = 0;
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
    trailing_silence = config->rule2_min_trailing_silence;
    check(config->rule1_min_trailing_silence == 2.4f && config->rule3_min_utterance_length == 10.f,
          "changing the speech endpoint must leave other rules alone");
    loaded_encoder = config->model_config.transducer.encoder;
    loaded_modeling_unit = config->model_config.modeling_unit ? config->model_config.modeling_unit : "";
    if (loaded_modeling_unit.empty()) {
        check(std::string(config->decoding_method) == "greedy_search" && !config->model_config.bpe_vocab &&
              !config->hotwords_buf, "X-ASR requires greedy search without hotword resources");
    }
    return new SherpaOnnxOnlineRecognizer;
}
void SherpaOnnxDestroyOnlineRecognizer(const SherpaOnnxOnlineRecognizer* recognizer) { delete recognizer; }
const SherpaOnnxOnlineStream* SherpaOnnxCreateOnlineStream(const SherpaOnnxOnlineRecognizer*) {
    return new SherpaOnnxOnlineStream;
}
void SherpaOnnxDestroyOnlineStream(const SherpaOnnxOnlineStream* stream) { delete stream; }
void SherpaOnnxOnlineStreamAcceptWaveform(const SherpaOnnxOnlineStream* stream, int32_t,
                                          const float* samples, int32_t count) {
    check(stream && !stream->finished, "audio sent after input finished");
    stream->pending += count;
    if (count != LIVE_SAMPLE_RATE) {  // Exclude the one-second flush.
        preview_input.insert(preview_input.end(), samples, samples + count);
    }
    ++accepted;
}
void SherpaOnnxOnlineStreamInputFinished(const SherpaOnnxOnlineStream* stream) {
    check(stream && !stream->finished, "input finished twice");
    stream->finished = true;
    ++closed;
}
int32_t SherpaOnnxIsOnlineStreamReady(const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream* stream) {
    return simulate_chunks && stream->pending >= chunk_samples + lookahead_samples;
}
void SherpaOnnxDecodeOnlineStream(const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream* stream) {
    stream->pending -= chunk_samples;
    stream->decoded = true;
}
void SherpaOnnxOnlineStreamReset(const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream* stream) {
    check(!stream->finished && stream->decoded, "reset requires a live decoded stream");
    stream->decoded = false;
    ++resets;
}
const SherpaOnnxOnlineRecognizerResult* SherpaOnnxGetOnlineStreamResult(
        const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream* stream) {
    auto* result = new SherpaOnnxOnlineRecognizerResult{};
    result->text = blank_result || (simulate_chunks && !stream->decoded) ? "" : "test";
    if (first_piece && stream->decoded) {
        result->tokens_arr = &first_piece;
        result->count = 1;
        result->text = first_piece + (*first_piece == ' ');
    }
    return result;
}
void SherpaOnnxDestroyOnlineRecognizerResult(const SherpaOnnxOnlineRecognizerResult* result) { delete result; }
int32_t SherpaOnnxOnlineStreamIsEndpoint(const SherpaOnnxOnlineRecognizer*, const SherpaOnnxOnlineStream* stream) {
    check(stream != nullptr, "callback destroyed active stream");
    if (simulate_chunks) return native_endpoints && stream->decoded;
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
            TemporaryDirectory model_dir(std::filesystem::temp_directory_path());
            for (const char* name : {"encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx", "tokens.txt"}) {
                std::ofstream file(model_dir.path() / name);
            }
            fails([&] { StreamingModel model(model_dir.path(), "API", StreamingModelKind::XAsr480); },
                  "X-ASR does not support hotwords");
            fails([&] { StreamingModel invalid(model_dir.path(), "", StreamingModelKind::XAsr480,
                                                std::chrono::milliseconds{0}); },
                  "Invalid trailing silence for streaming endpoint");
            StreamingModel shorter(model_dir.path(), "", StreamingModelKind::XAsr480, std::chrono::milliseconds{800});
            check(trailing_silence == .8f, "experimental trailing silence not applied");
            StreamingModel model(model_dir.path(), "", StreamingModelKind::XAsr480);
            check(trailing_silence == 1.6f, "product trailing silence changed");
            check(loaded_encoder == (model_dir.path() / "encoder.int8.onnx").string() &&
                  loaded_modeling_unit.empty(), "X-ASR must use its own layout");
            simulate_chunks = true;
            chunk_samples = 48 * 160;
            lookahead_samples = 13 * 160;
            native_endpoints = false;
            for (const char* suffix : {"价格3.", "OK!", "确定。", "下一步？", "3.14"}) {
                first_piece = suffix;
                unsigned cuts = 0;
                LiveReviewQueue queue([](const auto&) { return LiveReviewResult{"", false, "streaming_final"}; },
                                      [](const auto&) {});
                StreamingTranscriber stream(model, queue, [&](const LiveEvent& e) {
                    if (e.reason == "endpoint") ++cuts;
                }, PreviewLevel::Original, EndpointMode::ContinuousSentence);
                std::vector<float> samples(chunk_samples + lookahead_samples, .1f);
                stream.push(samples.data(), samples.size());
                const auto expected = std::string_view(suffix).find('.') == std::string_view::npos;
                check(cuts == unsigned(expected), "avoid splitting decimals and support sentence punctuation");
                stream.finish();
                queue.finish();
            }
            native_endpoints = true;
            first_piece = nullptr;
            for (size_t packet : {341, 2560}) {
                preview_input.clear();
                std::vector<float> source(2 * chunk_samples + lookahead_samples + 1);
                for (size_t i = 0; i < source.size(); ++i) source[i] = (i + 1) / 32000.f;
                std::vector<float> reviewed;
                std::vector<LiveEvent> endpoints;
                LiveReviewQueue queue([&](const auto& samples) {
                    reviewed.insert(reviewed.end(), samples.begin(), samples.end());
                    return LiveReviewResult{"", false, "streaming_final"};
                }, [](const auto&) {});
                StreamingTranscriber stream(model, queue, [&](const auto& e) {
                    if (e.reason == "endpoint") endpoints.push_back(e);
                }, PreviewLevel::Original, EndpointMode::ContinuousBilingual);
                for (size_t i = 0; i < source.size(); i += packet)
                    stream.push(source.data() + i, std::min(packet, source.size() - i));
                stream.finish();
                queue.finish();
                check(preview_input == source && reviewed == source, "X-ASR must preserve the exact audio");
                check(endpoints.size() == 3 && endpoints[0].end_sample == 7680 &&
                      endpoints[1].start_sample == 7680 && endpoints[1].end_sample == 15360 &&
                      endpoints[2].start_sample == 15360 && endpoints[2].end_sample == 17441,
                      "X-ASR must retain lookahead and flush the last sample");
            }
            {
                std::vector<LiveEvent> finals, endpoints;
                LiveReviewQueue queue([](const auto&) { return LiveReviewResult{"", false, "streaming_final"}; },
                                      [&](const auto& e) { finals.push_back(e); });
                StreamingTranscriber stream(model, queue, [&](const auto& e) {
                    if (e.reason == "endpoint") endpoints.push_back(e);
                }, PreviewLevel::Original, EndpointMode::ContinuousBilingual);
                for (auto piece : {" learn", "ing", " and", " don", "'t", "。", " 12", "34"}) {
                    first_piece = piece;
                    std::vector<float> samples(chunk_samples + (endpoints.empty() ? lookahead_samples : 0), .1f);
                    stream.push(samples.data(), samples.size());
                }
                first_piece = nullptr;
                stream.finish();
                queue.finish();
                const std::vector<bool> expected{false, true, false, false, true, true, false, false, false};
                check(endpoints.size() == expected.size() && finals.size() == expected.size(), "missing token boundary");
                for (size_t i = 0; i < expected.size(); ++i) {
                    check(endpoints[i].join_previous == expected[i] && finals[i].join_previous == expected[i],
                          "only a word continuation or punctuation can suppress a break");
                }
            }
            simulate_chunks = false;
            chunk_samples = 5120;
            lookahead_samples = 1280;
        }
        for (size_t packet : {341, 2560}) {
            simulate_chunks = true;
            const int before = closed;
            resets = 0;
            preview_input.clear();
            std::vector<float> source(2 * 5120 + 1280);
            for (size_t i = 0; i < source.size(); ++i) source[i] = (i + 1) / 16000.f;
            std::vector<float> reviewed;
            std::vector<LiveEvent> endpoints, finals;
            LiveReviewQueue queue([&](const auto& samples) {
                reviewed.insert(reviewed.end(), samples.begin(), samples.end());
                return reviewer(samples);
            }, [&](const auto& e) { if (e.kind == LiveEventKind::Final) finals.push_back(e); });
            StreamingModel model(directory.path(), "");
            StreamingTranscriber stream(model, queue, [&](const auto& e) {
                check(e.end_sample <= e.received_samples, "preview exceeds received audio");
                if (e.reason == "endpoint") endpoints.push_back(e);
            }, PreviewLevel::Original, EndpointMode::ContinuousBilingual);
            for (size_t i = 0; i < source.size(); i += packet)
                stream.push(source.data() + i, std::min(packet, source.size() - i));
            check(resets == 2 && closed == before, "native endpoints must preserve the stream");
            stream.finish();
            stream.finish();
            queue.finish();
            check(preview_input == source && reviewed == source, "lookahead must have exactly one owner");
            check(closed == before + 1 && endpoints.size() == 3 && finals.size() == 3,
                  "stop must drain the short tail once");
            for (int i = 0; i < 3; ++i) {
                const auto& e = endpoints[i];
                check(e.start_sample == i * 5120 && e.end_sample == std::min(11520, (i + 1) * 5120) &&
                      e.start_sample == finals[i].start_sample && e.end_sample == finals[i].end_sample &&
                      e.utterance_id == static_cast<uint64_t>(i + 1) && finals[i].utterance_id == e.utterance_id,
                      "preview and final must own the same contiguous audio");
                check(i == 2 ? e.received_samples == e.end_sample : e.received_samples > e.end_sample,
                      "lookahead must count towards preview latency");
            }
            simulate_chunks = false;
        }
        {
            simulate_chunks = true;
            std::vector<LiveEvent> finals;
            LiveReviewQueue queue(reviewer, [&](const auto& e) {
                if (e.kind == LiveEventKind::Final) finals.push_back(e);
            });
            StreamingModel model(directory.path(), "");
            StreamingTranscriber stream(model, queue, [](const auto&) {}, PreviewLevel::Original,
                                         EndpointMode::ContinuousBilingual);
            std::vector<float> pcm(6400, 0);
            pcm.front() = sample;
            stream.push(pcm.data(), pcm.size());
            blank_result = true;
            const std::vector<float> silence(16000, 0);
            stream.push(silence.data(), silence.size());
            blank_result = false;
            stream.push(&sample, 1);
            stream.finish();
            queue.finish();
            check(finals.size() == 2 && finals[0].end_sample == 5120 && finals[1].utterance_id == 2 &&
                  finals[1].start_sample == 22400 && finals[1].end_sample == 22401,
                  "blank digital silence after reset must skip review and preserve the next clock");
            simulate_chunks = false;
        }
        {
            StreamingModel model(directory.path(), "");
            std::vector<float> source(4 * LIVE_SAMPLE_RATE, .01f);
            source[3 * LIVE_SAMPLE_RATE] = -.08f;
            source[3 * LIVE_SAMPLE_RATE + 1] = .9f;
            auto run = [&](PreviewLevel level, size_t packet) {
                preview_input.clear();
                std::vector<float> original;
                LiveReviewQueue queue([&](const auto& audio) {
                    original.insert(original.end(), audio.begin(), audio.end());
                    return LiveReviewResult{"test", true, {}};
                }, [](const auto&) {});
                StreamingTranscriber stream(model, queue, [](const auto&) {}, level);
                size_t n = 0;
                while (n < source.size()) {
                    // Force a cut midway through the gain ramp.
                    const size_t cut = 2 * LIVE_SAMPLE_RATE;
                    if (n < cut && cut - n <= packet) forced_endpoints = 1;
                    const size_t count = std::min(packet, (n < cut ? cut : source.size()) - n);
                    stream.push(source.data() + n, count);
                    n += count;
                }
                stream.finish();
                queue.finish();
                check(original == source, "Preview gain must not change, pad or drop review samples");
                check(preview_input.size() == source.size(), "Preview sample clock changed");
                return preview_input;
            };
            const auto boosted = run(PreviewLevel::BoostQuiet, 2560);
            check(boosted == run(PreviewLevel::BoostQuiet, 341), "Gain must be independent of capture packet size");
            check(run(PreviewLevel::Original, 2560) == source, "Normal mode must preserve original samples");
            check(std::equal(boosted.begin(), boosted.begin() + LIVE_SAMPLE_RATE, source.begin()),
                  "Do not boost the initial second");
            check(boosted[2 * LIVE_SAMPLE_RATE] > .03f &&
                  boosted[3 * LIVE_SAMPLE_RATE - 1] == 8 * source.front(),
                  "Quiet speech must be raised gradually across endpoints up to the gain cap");
            check(std::abs(boosted[3 * LIVE_SAMPLE_RATE] + .25f) < .00001f &&
                  std::equal(boosted.begin() + 3 * LIVE_SAMPLE_RATE + 1, boosted.end(),
                             source.begin() + 3 * LIVE_SAMPLE_RATE + 1),
                  "Respect preview headroom and immediately restore unity for normal speech");
        }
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
