#include "audio.hpp"
#include "live_capture.hpp"
#include "model_manager.hpp"
#include "output.hpp"
#include "platform.hpp"
#include "streaming.hpp"
#include "transcriber.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <thread>

namespace {
struct Commands {
    std::mutex mutex;
    std::condition_variable changed;
    std::deque<std::string> pending;
    bool closed = false;

    std::string next(std::chrono::milliseconds wait) {
        std::unique_lock<std::mutex> lock(mutex);
        changed.wait_for(lock, wait, [&] { return closed || !pending.empty(); });
        if (pending.empty()) return closed ? "QUIT" : "";
        auto command = std::move(pending.front());
        pending.pop_front();
        return command;
    }
};
}

int main(int argc, char** argv) {
    try {
        std::string prompt;
        std::filesystem::path model_dir, replay;
        bool replay_realtime = false;
        for (int i = 1; i < argc; ++i) {
            const std::string option = argv[i];
            if (option == "--replay-realtime") { replay_realtime = true; continue; }
            if (++i == argc) throw std::runtime_error("Missing service option value");
            if (option == "-p") prompt = argv[i];
            else if (option == "-m") model_dir = argv[i];
            else if (option == "--replay") replay = argv[i];
            else throw std::runtime_error("Unknown service option");
        }
        const auto model = get_default_model_path(model_dir);
        Transcriber reviewer(model.string(), "auto", prompt, detect_backend(), false);
        if (!reviewer.prepare_decoder()) throw std::runtime_error(reviewer.error_message());
        const StreamingModel streaming_model(model.parent_path() / STREAMING_MODEL_DIRECTORY, prompt);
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
                std::mutex output_mutex;
                const auto emit_status = [&](const char* type) {
                    std::lock_guard<std::mutex> lock(output_mutex);
                    std::cout << "{\"type\":\"" << type << "\"}\n" << std::flush;
                };
                const auto emit = [&](const LiveEvent& event) {
                    std::lock_guard<std::mutex> lock(output_mutex);
                    write_live_event(std::cout, event);
                    std::cout.flush();
                };
                std::atomic<bool> review_cancelled{false};
                LiveReviewQueue queue([&](const std::vector<float>& audio) {
                    const auto result = reviewer.transcribe_samples(
                        audio, [&] { return review_cancelled.load(std::memory_order_relaxed); });
                    if (!result.success) throw std::runtime_error(reviewer.error_message());
                    bool reliable = true, broad = true;
                    std::string review_reason = "low_asr_confidence";
                    for (const auto& segment : result.segments) {
                        if (!segment.confidence) {
                            reliable = false;
                            review_reason = "confidence_unavailable";
                        }
                        for (const auto& reason : segment.review_reasons)
                            if (reason == "low_asr_confidence" || reason == "repetition") reliable = false;
                        broad &= segment.confidence && *segment.confidence >= .65;
                    }
                    return LiveReviewResult{result.full_text, reliable,
                        reliable ? "" : review_reason, reliable && broad};
                }, emit);
                StreamingTranscriber streaming(streaming_model, queue, emit);
                emit_status("ready");
                std::string command;
                do { command = commands.next(std::chrono::milliseconds(100)); }
                while (command != "START" && command != "QUIT");
                if (command == "QUIT") break;
                if (!replay.empty()) {
                    const auto samples = AudioReader(replay).read_all();
                    emit_status("run_start");
                    const auto replay_start = std::chrono::steady_clock::now();
                    for (size_t offset = 0; offset < samples.size(); offset += 2560) {
                        auto wait = std::chrono::milliseconds(0);
                        if (replay_realtime) {
                            const auto due = replay_start + std::chrono::microseconds(offset * 1000000 / 16000);
                            wait = std::max(wait, std::chrono::duration_cast<std::chrono::milliseconds>(due - std::chrono::steady_clock::now()));
                        }
                        const auto control = commands.next(wait);
                        if (control == "STOP" || control == "QUIT") { quitting = control == "QUIT"; break; }
                        streaming.push(samples.data() + offset, std::min(size_t(2560), samples.size() - offset));
                    }
                } else {
                    LiveCapture capture([&](const auto& samples) { streaming.push(samples.data(), samples.size()); });
                    if (!capture.start()) throw std::runtime_error(capture.error_message());
                    emit_status("run_start");
                    for (;;) {
                        const auto control = commands.next(std::chrono::milliseconds(50));
                        if (control == "STOP" || control == "QUIT") { quitting = control == "QUIT"; break; }
                        if (capture.failed()) throw std::runtime_error(capture.error_message());
                    }
                    capture.stop();
                    if (capture.failed()) throw std::runtime_error(capture.error_message());
                }
                const auto review_deadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
                emit_status("capture_stopped");
                streaming.finish();
                queue.finish_until(review_deadline);
                review_cancelled.store(true, std::memory_order_relaxed);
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
