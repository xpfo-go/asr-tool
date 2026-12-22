#include "src/domains/dictation/live_review.hpp"
#include "src/adapters/media/audio.hpp"
#include "src/domains/dictation/live.hpp"
#include "src/domains/models/model_manager.hpp"
#include "src/domains/transcripts/output.hpp"
#include "src/adapters/platform/platform.hpp"
#include "src/adapters/recognition/zipformer/streaming.hpp"
#include "src/domains/transcription/transcriber.hpp"
#include "src/adapters/recognition/whisper/whisper_decoder.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <iomanip>
#include <memory>
#include <stdexcept>

int main(int argc, char** argv) {
    try {
        if (argc < 2) throw std::runtime_error("Expected AUDIO (-m REVIEW_MODEL_DIR | --no-review) --stream-model-dir STREAM_MODEL_DIR -o OUTPUT.jsonl");
        std::filesystem::path model_dir, streaming_dir, destination;
        std::string prompt;
        bool sentences = false, paced = true, x_asr = false, continuous = false, direct = false;
        std::chrono::milliseconds trailing_silence{1600};
        for (int i = 2; i < argc; ++i) {
            const std::string option = argv[i];
            if (option == "--sentence-endpoints") { sentences = true; continue; }
            if (option == "--no-review") { direct = true; continue; }
            if (option == "--x-asr") { x_asr = true; continue; }
            if (option == "--continuous") { continuous = true; continue; }
            if (option == "--unpaced") { paced = false; continue; }
            if (++i == argc) throw std::runtime_error("Missing value for " + option);
            if (option == "-m") model_dir = argv[i];
            else if (option == "--stream-model-dir") streaming_dir = argv[i];
            else if (option == "--endpoint-ms") {
                const std::string value = argv[i];
                if (value != "800" && value != "1600") throw std::runtime_error("Invalid endpoint");
                trailing_silence = std::chrono::milliseconds{std::stoi(value)};
            } else if (option == "-p") prompt = argv[i];
            else if (option == "-o") destination = argv[i];
            else throw std::runtime_error("Unsupported replay option: " + option);
        }
        if (model_dir.empty() != direct || streaming_dir.empty() || destination.empty())
            throw std::runtime_error("Missing replay model/output path");
        auto reader = open_audio(argv[1]);
        const auto samples = reader.read_all();
        if (samples.empty()) throw std::runtime_error("Empty public replay");
        using Clock = std::chrono::steady_clock;
        const auto loading = Clock::now();
        std::unique_ptr<Transcriber> transcriber;
        if (!direct) {
            const auto path = get_default_model_path(model_dir);
            const auto device = asr::inference::whisper_device("auto", std::filesystem::file_size(path));
            transcriber = std::make_unique<Transcriber>(path.string(), "auto", prompt,
                                                        whisper_decoder::adapter(device), false);
            if (!transcriber->prepare_decoder()) throw std::runtime_error(transcriber->error_message());
        }
        auto review = [&](const std::vector<float>& audio) {
            if (direct) return LiveReviewResult{"", false, "streaming_final"};
            const auto result = transcriber->transcribe_samples(audio);
            if (!result.success) throw std::runtime_error(transcriber->error_message());
            return assess_live_review(result);
        };
        const auto loaded = Clock::now();
        const StreamingModel stream_model(streaming_dir, prompt, x_asr ? StreamingModelKind::XAsr480
                                                                      : StreamingModelKind::Bilingual,
                                          trailing_silence);
        if (sentences && (!x_asr || !continuous || !direct))
            throw std::invalid_argument("Sentence endpoints require direct continuous X-ASR");
        const auto mode = sentences ? EndpointMode::ContinuousSentence : continuous ? EndpointMode::ContinuousBilingual : EndpointMode::Restart;
        // Warm the models on public audio. A fresh decoder starts the measured replay.
        const std::vector<float> warm(samples.begin(), samples.begin() + std::min(samples.size(), size_t(10 * LIVE_SAMPLE_RATE)));
        if (!direct) review(warm);
        {
            LiveReviewQueue warm_queue([](const auto&) { return LiveReviewResult{}; }, [](const auto&) {});
            StreamingTranscriber warm_stream(stream_model, warm_queue, [](const auto&) {}, PreviewLevel::Original, mode);
            warm_stream.push(warm.data(), warm.size());
            warm_stream.finish();
            warm_queue.finish();
        }
        std::ofstream output(destination);
        if (!output) throw std::runtime_error("Could not open replay output");
        std::mutex output_mutex;
        std::atomic<int64_t> received{0};
        Clock::time_point epoch;
        auto sink = [&](const LiveEvent& original) {
            std::lock_guard<std::mutex> lock(output_mutex);
            auto event = original;
            event.emitted_seconds = std::chrono::duration<double>(Clock::now() - epoch).count();
            event.received_samples = received.load();
            write_live_event(output, event);
            if (!output.flush()) throw std::runtime_error("Could not write replay event");
        };
        LiveReviewQueue queue(review, sink);
        StreamingTranscriber streaming(stream_model, queue, sink, PreviewLevel::Original, mode);
        epoch = Clock::now();
        output << std::setprecision(12) << "{\"type\":\"run_start\",\"duration\":" << samples.size() / 16000.0
               << ",\"paced\":" << (paced ? "true" : "false") << ",\"sample_rate\":16000,\"chunk_samples\":2560,"
                  "\"max_utterance_seconds\":20,\"review_limit_seconds\":20,\"stream_threads\":2,"
               << "\"model\":\"" << (x_asr ? "x-asr" : "zipformer") << "\","
               << "\"sentence_endpoints\":" << (sentences ? "true" : "false") << ","
               << "\"continuous\":" << (continuous ? "true" : "false") << ","
               << "\"stream_beam_paths\":" << (x_asr ? 1 : 4) << ","
               << "\"review\":\"" << (direct ? "none" : "whisper") << "\","
               << "\"endpoint_silence_seconds\":" << trailing_silence.count() / 1000.0
               << ",\"final_padding_seconds\":1,\"review_model_load_seconds\":"
               << (direct ? 0.0 : std::chrono::duration<double>(loaded - loading).count())
               << ",\"warmup_seconds\":" << std::chrono::duration<double>(epoch - loaded).count() << "}\n";
        for (size_t offset = 0; offset < samples.size();) {
            const size_t count = std::min(size_t(2560), samples.size() - offset);
            const size_t end = offset + count;
            if (paced) std::this_thread::sleep_until(epoch + std::chrono::microseconds(end * 1000000 / LIVE_SAMPLE_RATE));
            received.store(static_cast<int64_t>(end));
            streaming.push(samples.data() + offset, count);
            offset = end;
        }
        streaming.finish();
        queue.finish();
        output << "{\"type\":\"run_end\",\"received_samples\":" << received.load()
               << ",\"peak_review_samples\":" << queue.peak_pending_samples()
               << ",\"pending_review_samples\":" << queue.pending_samples()
               << ",\"elapsed_seconds\":" << std::chrono::duration<double>(Clock::now() - epoch).count() << "}\n";
        if (!output.flush()) throw std::runtime_error("Could not finalize replay output");
        return 0;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "[ERROR] %s\n", error.what());
        return 1;
    }
}
