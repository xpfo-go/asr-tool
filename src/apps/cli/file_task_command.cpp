#include "src/apps/cli/file_task_command.hpp"

#include "src/adapters/platform/platform.hpp"
#include "src/adapters/speakers/sherpa/diarizer.hpp"
#include "src/domains/models/model_manager.hpp"
#include "src/adapters/recognition/zipformer/streaming.hpp"

#include "src/domains/models/x_asr_model.hpp"
#include "src/domains/transcripts/output.hpp"
#include <atomic>
#include <chrono>
#include <mutex>
#include <whisper.h>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif

#include <algorithm>
#include <cerrno>
#include <charconv>
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <string_view>

namespace asr::tasks {
namespace {

// Raw PCM from an authenticated streaming session. No device or audio file is opened here.
int stream_pcm() {
    if (!prepare_profile("x-asr")) return 3;
    StreamingModel model(x_asr_directory(), "", StreamingModelKind::XAsr480);
    std::mutex writer;
    uint64_t count = 0;
    std::atomic<int64_t> received{0};
    const auto epoch = std::chrono::steady_clock::now();
    auto emit = [&](LiveEvent event) {
        std::lock_guard<std::mutex> guard(writer);
        count = std::max(count, event.utterance_id);
        event.received_samples = received.load();
        event.emitted_seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - epoch).count();
        write_live_event(std::cout, event);
        std::cout.flush();
    };
    LiveReviewQueue queue([](const auto&) { return LiveReviewResult{"", false, "streaming_final"}; }, emit);
    StreamingTranscriber stream(model, queue, emit, PreviewLevel::Original, EndpointMode::ContinuousBilingual);
    std::cout << R"({"type":"run_start","mode":"remote","sample_rate":16000,"stream_model":")"
              << X_ASR_STREAM_MODEL << "\"}" << std::endl;
    int16_t block[1600];
    float samples[1600];
    while (std::cin.read(reinterpret_cast<char*>(block), sizeof(block)) || std::cin.gcount()) {
        if (std::cin.gcount() % 2) return 1;
        const auto n = static_cast<size_t>(std::cin.gcount()) / 2;
        for (size_t i = 0; i < n; ++i) samples[i] = block[i] / 32768.0f;
        received += n;
        stream.push(samples, n);
    }
    if (!std::cin.eof() || std::cin.bad()) return 4;
    stream.finish();
    queue.finish();
    write_live_end(std::cout, received.load(), queue.pending_samples(), count, LiveRunOutcome::Completed);
    return std::cout.flush() ? 0 : 4;
}

// Private child of the network-denied MLX worker. Read the very same mono
// PCM used by the aligner rather than decoding the recording a second time.
int process_pcm(std::string_view length, bool bilingual) {
    int count = 0;
    const auto end = length.data() + length.size();
    const auto parsed = std::from_chars(length.data(), end, count);
    if (parsed.ec != std::errc{} || parsed.ptr != end || count <= 0) return 1;
    if (bilingual && count > 60 * LIVE_SAMPLE_RATE) return 1;
    std::vector<float> audio;
    float block[16384];
    while (audio.size() < static_cast<size_t>(count)) {
        const size_t n = std::min(std::size(block), static_cast<size_t>(count) - audio.size());
        if (!std::cin.read(reinterpret_cast<char*>(block), n * sizeof(float))) return 1;
        if (!std::all_of(block, block + n, [](float sample) { return std::isfinite(sample); })) return 1;
        audio.insert(audio.end(), block, block + n);
    }
    if (std::cin.peek() != EOF) return 1;

    std::string error, model;
    const auto directory = get_default_model_path().parent_path();
    if (bilingual) {
        StreamingModel recognizer(directory / STREAMING_MODEL_DIRECTORY, "");
        LiveReviewQueue queue([](const auto&) { return LiveReviewResult{}; }, [](const auto&) {});
        StreamingTranscriber stream(recognizer, queue, [](const LiveEvent& event) {
            if (event.reason == "endpoint") std::cout << event.text << '\n';
        });
        stream.push(audio.data(), audio.size());
        stream.finish();
        queue.finish();
        return std::cout.flush() ? 0 : 1;
    }
    auto turns = diarize(audio, directory, error, model, [](size_t done, size_t total) {
        std::cout << "progress " << done << ' ' << total << std::endl;
    }, /*check_single_speaker=*/true);
    if (turns.empty()) return 3;
    refine_diarization(audio, directory, turns, error);
    std::cout << "model " << model << '\n' << std::setprecision(15);
    for (const auto& turn : turns) {
        std::cout << "turn " << turn.start_ms / 1000 << ' ' << turn.end_ms / 1000
                  << ' ' << turn.speaker << ' ' << turn.confidence << '\n';
    }
    return std::cout.flush() ? 0 : 1;
}

}  // namespace

void select_file_engine(FileOptions& options) {
    if (options.whisper || options.meeting || !options.prompt.empty()) return;
#ifdef __APPLE__
    options.select_default();
    const char* engine = std::getenv("ASR_QWEN_RUNTIME");
    options.transformers = options.qwen && !options.check_facts && engine && std::string_view(engine) == "transformers";
    if (options.qwen && !options.accurate && !options.fast && !options.transformers &&
        !options.check_facts && options.language != "zh-en" &&
        asr::inference::probe_whisper_hardware(false).pressure == "critical") {
        options.fast = true;
    }
#else
    if (!options.qwen) options.select_default(portable_qwen_available(options.fast, options.accurate));
    options.transformers = options.qwen;
#endif
}

int run_file_task_command(int argc, char* argv[], SourceFingerprint fingerprint,
                          const CancellationCheck& cancelled) {
    std::string operation = argc >= 3 ? argv[2] : "";
    if (operation == "resume") operation = "retry";
    if ((operation == "list" || operation == "catalog") && argc == 3)
        return run_file_task(operation, "", {}, false, OutputFormat::Json, fingerprint, cancelled);
#ifdef _WIN32
    if (operation == "_live-pcm" || operation == "_speaker-vectors" || operation == "_speaker-turns" || operation == "_bilingual-preview")
        _setmode(_fileno(stdin), _O_BINARY);
#endif
    if (operation == "_live-pcm" && argc == 3) return stream_pcm();
    if (operation == "_speaker-vectors" && argc == 4) {
        const std::string_view arg(argv[3]);
        size_t count = 0;
        const auto end = arg.data() + arg.size();
        const auto parsed = std::from_chars(arg.data(), end, count);
        if (parsed.ec != std::errc{} || parsed.ptr != end || count == 0 || count > 4096) return 1;
        return stream_speaker_vectors(get_default_model_path().parent_path(), count,
                                      std::cin, std::cout) ? 0 : 3;
    }
    if (operation == "_speaker-turns" && argc == 4) return process_pcm(argv[3], false);
    if (operation == "_bilingual-preview" && argc == 4) return process_pcm(argv[3], true);
    const bool run = operation == "run" || operation == "match";
    bool valid = argc >= 4, stream_progress = false;
    OutputFormat result_format = OutputFormat::Json;
    FileOptions options;
    if (run) {
        for (int i = 4; i < argc; ++i) {
            const std::string option = argv[i];
            if (option == "--quality" && i + 1 < argc) {
                const std::string_view value(argv[++i]);
                if (value != "fast" && value != "auto" && value != "accurate") { valid = false; break; }
                options.fast = value == "fast";
                options.accurate = value == "accurate";
            }
            else if (option == "--no-speakers") options.no_speakers = true;
            else if (option == "--check-facts") options.check_facts = true;
            else if (option == "--whisper") options.whisper = true;
            else if (option == "--qwen") options.qwen = true;
            else if (option == "--qwen-meeting" || option == "--meeting") options.meeting = true;
            else if (option == "--check-speakers") options.check_speakers = true;
            else if (option == "--review") options.check_facts = options.check_speakers = true;
            else if (option == "--progress") stream_progress = true;
            else if ((option == "-p" || option == "--prompt") && i + 1 < argc) options.prompt = argv[++i];
            else if ((option == "-l" || option == "--language") && i + 1 < argc) {
                options.language = argv[++i];
            }
            else { valid = false; break; }
        }
    } else if (operation == "retry" && argc == 5 && std::string_view(argv[4]) == "--progress") {
        stream_progress = true;
    } else if (operation == "result" && argc == 6 &&
               (std::string_view(argv[4]) == "-f" || std::string_view(argv[4]) == "--format")) {
        const std::string_view format = argv[5];
        if (format == "txt") result_format = OutputFormat::Text;
        else if (format == "srt") result_format = OutputFormat::Srt;
        else if (format == "vtt") result_format = OutputFormat::Vtt;
        else valid = format == "json";
    } else {
        valid = argc == 4;
    }
    if ((!run && operation != "retry" && operation != "status" &&
         operation != "cancel" && operation != "discard-progress" && operation != "result") || !valid) {
#ifdef __APPLE__
        std::cerr << "Usage: asr-tool task run FILE [--quality auto|fast|accurate] [-p TERMS] [-l LANGUAGE] [--no-speakers] [--whisper | --qwen | --qwen-meeting] [--check-facts] [--check-speakers] [--progress]\n"
#else
        std::cerr << "Usage: asr-tool task run FILE [--quality auto|fast|accurate] [-p TERMS] [-l LANGUAGE] [--no-speakers] [--whisper | --qwen] [--progress]\n"
#endif
                     "       asr-tool task list (20 latest tasks, JSON Lines)\n"
                     "       asr-tool task {status|cancel|discard-progress} TASK_ID\n"
                     "       asr-tool task {retry|resume} TASK_ID [--progress]\n"
                     "       asr-tool task result TASK_ID [-f json|txt|srt|vtt]\n"
#ifdef __APPLE__
                     "       Apple Silicon defaults to Qwen (zh). Prompts and other languages use Whisper.\n"
                     "       --whisper: native recognition with speakers by default. Use --no-speakers for text only.\n"
                     "       --meeting --review: Chinese meeting with fact and speaker listening cues.\n"
                     "       --qwen-meeting: local MLX draft with experimental anonymous speaker labels and alignment.\n"
                     "       --qwen: local MLX draft without speakers or prompt (default zh; auto, zh, en, zh-en).\n";
#else
                     "       Use --qwen for a Mandarin-led draft or --whisper for speaker labels.\n";
#endif
        return operation.empty() || operation == "--help" ? 0 : 1;
    }
#ifndef __APPLE__
    if (options.meeting || options.check_facts || options.check_speakers) {
        std::cerr << "[ERROR] Use --whisper for speakers. Qwen meeting review requires macOS.\n";
        return 1;
    }
#endif
    if (run) select_file_engine(options);
    if (const auto error = options.error([](const char* code) { return whisper_lang_id(code) >= 0; })) {
        std::cerr << "[ERROR] " << *error << '\n';
        return 1;
    }
    return run_file_task(operation, argv[3], options, stream_progress, result_format, fingerprint, cancelled);
}

}  // namespace asr::tasks
