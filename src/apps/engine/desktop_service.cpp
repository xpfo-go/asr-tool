#include "src/domains/dictation/live_review.hpp"
#include "src/adapters/media/audio.hpp"
#include "src/adapters/platform/live_capture.hpp"
#include "src/domains/models/model_manager.hpp"
#include "src/domains/transcripts/output.hpp"
#include "src/adapters/platform/platform.hpp"
#include "src/adapters/recognition/qwen/qwen_live.hpp"
#include "src/contracts/native/source_sha256.hpp"
#include "src/adapters/recognition/zipformer/streaming.hpp"
#include "src/domains/transcription/transcriber.hpp"
#include "src/domains/models/x_asr_model.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdlib>
#include <deque>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <string_view>
#include <thread>

namespace {
struct Commands {
    std::mutex mutex;
    std::condition_variable changed;
    std::deque<std::string> pending;
    bool closed = false;

    std::string next_until(std::chrono::steady_clock::time_point deadline) {
        std::unique_lock<std::mutex> lock(mutex);
        changed.wait_until(lock, deadline, [&] { return closed || !pending.empty(); });
        if (pending.empty()) return closed ? "QUIT" : "";
        auto command = std::move(pending.front());
        pending.pop_front();
        return command;
    }

    std::string next(std::chrono::milliseconds wait) {
        return next_until(std::chrono::steady_clock::now() + wait);
    }
};
}

int main(int argc, char** argv) {
    try {
        std::string prompt;
        std::filesystem::path model_dir, replay;
        bool replay_realtime = false, qwen_review = false, english = false, x_asr = false;
        auto level = PreviewLevel::Original;
        auto mode = EndpointMode::Restart;
        for (int i = 1; i < argc; ++i) {
            const std::string option = argv[i];
            if (option == "--replay-realtime") { replay_realtime = true; continue; }
            if (option == "--qwen-review") { qwen_review = true; continue; }
            if (option == "--english-dictation") { english = true; continue; }
            if (option == "--x-asr") { x_asr = true; continue; }
            if (option == "--continuous-speech") { mode = EndpointMode::ContinuousBilingual; continue; }
            if (option == "--boost-quiet") { level = PreviewLevel::BoostQuiet; continue; }
            if (++i == argc) throw std::runtime_error("Missing service option value");
            if (option == "-p") prompt = argv[i];
            else if (option == "-m") model_dir = argv[i];
            else if (option == "--replay") replay = argv[i];
            else throw std::runtime_error("Unknown service option");
        }
        if (x_asr && (qwen_review || english || mode != EndpointMode::Restart || !prompt.empty()))
            throw std::runtime_error("X-ASR uses its own continuous stream without review or hotwords");
        const auto profile = english ? "english" : qwen_review ? "bilingual" : "dictation";
        if (x_asr && !std::getenv("ASR_X_ASR_HOME") && !prepare_profile("x-asr"))
            throw std::runtime_error("Unable to prepare X-ASR");
        if (!x_asr && model_dir.empty() && !prepare_profile(profile))
            throw std::runtime_error("Unable to prepare speech models");
        const auto model = x_asr ? std::filesystem::path{} : get_default_model_path(model_dir);
        if (english && (!qwen_review || mode != EndpointMode::Restart))
            throw std::runtime_error("English dictation requires Qwen review without bilingual continuity");
        if (english && !english_streaming_model_ready(model.parent_path()))
            throw std::runtime_error("Prepare the English streaming model before English dictation");
        std::unique_ptr<Transcriber> reviewer;
        std::unique_ptr<QwenLive> qwen;
        if (!qwen_review && !x_asr) {
            reviewer = std::make_unique<Transcriber>(model.string(), "auto", prompt, detect_backend(), false);
            if (!reviewer->prepare_decoder()) throw std::runtime_error(reviewer->error_message());
        }
        const auto streaming_dir = x_asr ? x_asr_directory() : model.parent_path() /
            (english ? ENGLISH_STREAMING_MODEL_DIRECTORY : STREAMING_MODEL_DIRECTORY);
        if (x_asr) {
            mode = EndpointMode::ContinuousBilingual;
        } else if (mode == EndpointMode::ContinuousBilingual) {
            if (!qwen_review) throw std::runtime_error("Continuous dictation requires Qwen review");
            // sherpa's C API does not expose ChunkShift. Only use the verified
            // 32-frame step with the exact encoder we measured.
            if (source_sha256(streaming_dir / "encoder-epoch-99-avg-1.int8.onnx", {}) !=
                "8fa764187a261844f859d7143ebaa563af5d10adfece4c18a8f414c88cba2a9b")
                throw std::runtime_error("Unsupported encoder for continuous dictation");
        }
        const StreamingModel streaming_model(streaming_dir, prompt,
            x_asr ? StreamingModelKind::XAsr480 :
            english ? StreamingModelKind::English : StreamingModelKind::Bilingual);
        Commands commands;
        // This thread owns stdin and ends on QUIT/EOF; the UI always closes its pipe.
        std::thread input([&] {
            std::string line;
            while (std::getline(std::cin, line)) {
                if (line != "START" && line != "STOP" && line != "QUIT") continue;
                {
                    std::lock_guard<std::mutex> lock(commands.mutex);
                    if (commands.pending.size() < 16) commands.pending.push_back(line);
                    if (line == "QUIT") commands.closed = true;
                }
                commands.changed.notify_one();
                if (line == "QUIT") return;
            }
            std::lock_guard<std::mutex> lock(commands.mutex);
            commands.closed = true;
            commands.changed.notify_one();
        });
        // On an exceptional exit stdin may still be blocked. Exit the process
        // after reporting failure rather than destructing a joinable reader.
        bool quitting = false;
        int status = 0;
        try {
            while (!quitting) {
                if (qwen_review && (!qwen || !qwen->connected())) qwen = std::make_unique<QwenLive>(english);
                std::mutex output_mutex;
                // IDs start at one in each session. Review callbacks may finish out of order.
                uint64_t utterance_count = 0;
                const auto emit_status = [&](std::string_view type, bool capture_failed = false) {
                    std::lock_guard<std::mutex> lock(output_mutex);
                    std::cout << "{\"type\":\"" << type << "\"";
                    if (capture_failed) std::cout << ",\"reason\":\"capture_failed\"";
                    if (type == "run_end") std::cout << ",\"utterance_count\":" << utterance_count;
                    std::cout << "}\n" << std::flush;
                };
                const auto emit = [&](const LiveEvent& event) {
                    std::lock_guard<std::mutex> lock(output_mutex);
                    utterance_count = std::max(utterance_count, event.utterance_id);
                    write_live_event(std::cout, event);
                    std::cout.flush();
                };
                std::atomic<bool> review_cancelled{false};
                LiveReviewQueue queue([&](const std::vector<float>& audio) {
                    if (x_asr) return LiveReviewResult{"", false, "streaming_final"};
                    if (qwen) return qwen->review(audio);
                    const auto result = reviewer->transcribe_samples(
                        audio, [&] { return review_cancelled.load(std::memory_order_relaxed); });
                    if (!result.success) throw std::runtime_error(reviewer->error_message());
                    return assess_live_review(result);
                }, emit);
                StreamingTranscriber streaming(streaming_model, queue, emit, level, mode);
                emit_status("ready");
                std::string command;
                do { command = commands.next(std::chrono::milliseconds(100)); }
                while (command != "START" && command != "QUIT");
                if (command == "QUIT") break;
                bool capture_failed = false;
                std::chrono::steady_clock::time_point review_deadline;
                if (!replay.empty()) {
                    const auto samples = AudioReader(replay).read_all();
                    emit_status("run_start");
                    const auto replay_start = std::chrono::steady_clock::now();
                    for (size_t offset = 0; offset < samples.size(); offset += 2560) {
                        const auto count = std::min(size_t(2560), samples.size() - offset);
                        // A capture callback cannot deliver the packet before its
                        // last sample. Include the final short packet in the clock.
                        const auto due = replay_start + std::chrono::microseconds(
                            replay_realtime ? (offset + count) * 1000000 / LIVE_SAMPLE_RATE : 0);
                        std::string control;
                        do { control = commands.next_until(due); } while (control == "START");
                        if (control == "STOP" || control == "QUIT") { quitting = control == "QUIT"; break; }
                        streaming.push(samples.data() + offset, count);
                    }
                    review_deadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
                    emit_status("capture_stopped");
                } else {
                    LiveCapture capture([&](const auto& samples) { streaming.push(samples.data(), samples.size()); });
                    if (!capture.start()) throw std::runtime_error(capture.error_message());
                    emit_status("run_start");
                    for (;;) {
                        const auto control = commands.next(std::chrono::milliseconds(50));
                        if (control == "STOP" || control == "QUIT") { quitting = control == "QUIT"; break; }
                        if (capture.failed()) break;
                    }
                    // Suspend writes immediately on a known producer fault.
                    const bool fault_reported = capture.failed() && !capture.sink_failed();
                    if (fault_reported) emit_status("capture_stopped", true);
                    capture.stop_input();
                    review_deadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
                    capture_failed = capture.failed();
                    if (!fault_reported && !capture.sink_failed())
                        emit_status("capture_stopped", capture_failed);
                    capture.stop();
                    if (capture.sink_failed()) throw std::runtime_error(capture.error_message());
                    if (capture_failed) {
                        std::cerr << "[ERROR] " << capture.error_message() << '\n';
                    }
                }
                streaming.finish();
                queue.finish_until(review_deadline);
                review_cancelled.store(true, std::memory_order_relaxed);
                if (capture_failed) {
                    emit_status("error", true);
                    status = 1;
                    break;
                }
                emit_status("run_end");
            }
        } catch (const std::exception& error) {
            std::cerr << "[ERROR] " << error.what() << '\n';
            std::cout << "{\"type\":\"error\"}\n" << std::flush;
            status = 1;
        }
        if (status) { std::cerr.flush(); std::_Exit(status); }
        input.join();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "[ERROR] " << error.what() << '\n';
        std::cout << "{\"type\":\"error\"}\n" << std::flush;
        return 1;
    }
}
