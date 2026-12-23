#include <cctype>
#include "src/apps/cli/hardware.hpp"
#include "src/domains/dictation/live_review.hpp"
#include "src/adapters/media/audio.hpp"
#include "src/adapters/platform/live_capture.hpp"
#include "src/domains/models/model_manager.hpp"
#include "src/domains/transcripts/output.hpp"
#include "src/adapters/platform/platform.hpp"
#include "src/adapters/recognition/zipformer/streaming.hpp"
#include "src/domains/transcription/transcriber.hpp"
#include "src/adapters/recognition/whisper/whisper_decoder.hpp"
#include "src/contracts/native/types.hpp"

#include <whisper.h>
#ifdef ASR_FILE_TASKS
#include "src/apps/cli/file_task_command.hpp"
#include "src/adapters/platform/runtime_paths.hpp"
#include "src/contracts/native/source_sha256.hpp"
#ifdef __APPLE__
#include "src/domains/models/x_asr_model.hpp"
#endif
#ifdef _WIN32
#include "src/adapters/platform/windows_process.hpp"
#else
#include <fcntl.h>
#include <unistd.h>
#endif
#endif

#include <cstdio>
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <csignal>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <limits>
#include <memory>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

#ifndef ASR_VERSION
#define ASR_VERSION "unknown"
#endif

namespace {

#ifdef ASR_FILE_TASKS
static_assert(std::atomic<bool>::is_always_lock_free, "Signal cancellation requires a lock-free flag");
std::atomic<bool> file_cancel_requested{false};

int launch_agent(int argc, char* argv[], bool remote_cli = false) {
#ifdef _WIN32
    const bool http = std::string_view(argv[1]) == "serve";
    _putenv_s("ASR_AGENT_ENTRY", http ? "serve" : "mcp");
    _putenv_s("PYTHONUTF8", "1");
    _putenv_s("PYTHONDONTWRITEBYTECODE", "1");
    for (const char* name : {"ASR_OFFLINE", "HF_HUB_OFFLINE"}) {
        if (const auto* value = std::getenv(name); value && std::string_view(value) == "1")
            _putenv_s("UV_OFFLINE", "1");
    }
    std::vector<std::filesystem::path> args{"uv", "run", "--script",
        asr::runtime::model_resources() / "agent.py", "--asr", asr::runtime::executable_path()};
    if (http) args.emplace_back("--http");
    if (remote_cli) args.emplace_back("--remote-cli");
    for (int i = remote_cli ? 1 : 2; i < argc; ++i) args.push_back(std::filesystem::u8path(argv[i]));
    return asr::windows::Process(args).wait().value();
#else
    const auto script = asr::runtime::model_resources() / "apps/mcp/launch.sh";
    const auto binary = asr::runtime::executable_path();
    if (!std::filesystem::is_regular_file(script)) {
        std::fprintf(stderr, "Missing MCP resources. Reinstall the complete CLI package.\n");
        return 1;
    }
    std::vector<std::string> args{"bash", script.string(), "--asr", binary.string()};
    if (std::string_view(argv[1]) == "serve") args.emplace_back("--http");
    if (remote_cli) args.emplace_back("--remote-cli");
    args.insert(args.end(), argv + (remote_cli ? 1 : 2), argv + argc);
    std::vector<char*> command;
    for (auto& argument : args) command.push_back(argument.data());
    command.push_back(nullptr);
    execv("/bin/bash", command.data());
    std::perror("Launching MCP");
    return 1;
#endif
}

void request_file_cancel(int) {
    file_cancel_requested.store(true, std::memory_order_relaxed);
}

#endif

#ifdef __APPLE__
volatile std::sig_atomic_t live_stop_requested = 0;

void request_live_stop(int) {
    live_stop_requested = 1;
}
#endif

void print_help(const char* prog) {
    (void)fprintf(stderr,
                  "用法: %s [选项] <输入文件>\n"
#ifdef __APPLE__
                  "       %s --live [选项]\n\n"
#else
                  "       %s task run FILE [选项]\n\n"
#endif
                  "将音频或视频文件转写为文字和字幕\n\n"
                  "常用: asr-tool meeting.mp4 -p \"项目名、术语\"\n"
                  "      asr-tool meeting.mp4 -o meeting.json\n\n"
                  "参数:\n"
                  "  <输入文件>                音频/视频文件路径\n\n"
                  "选项:\n"
                  "  -o, --output <路径>      输出路径 (默认: 输入文件旁的同名 .txt)\n"
                  "  -l, --language <语言>     源语言，如 zh/en/ja/auto (Qwen 默认 zh，Whisper 默认 auto)\n"
                  "  -p, --prompt <文本>      行业术语、姓名等识别提示\n"
                  "  -m, --model-dir <路径>   指定 .bin 模型目录（默认使用共享模型缓存）\n"
                  "  -f, --format <格式>      text/json/srt/vtt (默认按 -o 扩展名选择)\n"
#ifdef __APPLE__
                  "  --live                   使用默认麦克风实时转写，输出 JSONL\n"
                  "  --sentence-endpoints     X-ASR 遇到明确句末标点时提前定稿（试用）\n"
                  "  --x-asr                  配合 --live 使用中英混说原稿模式，不加载 Whisper\n"
#endif
                  "  -v, --verbose             显示详细日志\n"
                  "  --no-speakers             仅转写，跳过说话人分析\n"
#ifdef __APPLE__
                  "  --qwen | --qwen-meeting   Apple Silicon 文件默认 Qwen，会议模式增加说话人分析\n"
                  "  --whisper                显式使用 Whisper，术语、其他语言或 -m 自动选用\n"
                  "  --meeting --review  中文会议，核对事实和说话人，输出 JSON\n"
#elif defined(ASR_FILE_TASKS)
                  "  --qwen | --whisper       Qwen3-ASR (Transformers) 或 Whisper\n"
#endif
#ifdef ASR_FILE_TASKS
                  "  task run FILE       提交文件任务，另见 task --help\n"
                  "  mcp [JSON] [--audio FILE]  为 Agent 启动 stdio 服务（需要 uv）\n"
                  "  serve [JSON] [--audio FILE]  HTTP 上传与 MCP（需要 ASR_HTTP_TOKEN）\n"
#endif
                  "  --server URL             上传到指定服务器转写（使用 ASR_TOKEN）\n"
                  "  models migrate [--dry-run]  离线迁移旧版权重到 Hugging Face 缓存\n"
                  "  models plan portable     查看 Transformers 将使用的模型和设备\n"
                  "  hardware                 列出 Whisper 本机设备和内存预算，输出 JSON\n"
                  "  --whisper-device <名称>   文件使用 Whisper，选择 auto/cpu/metal/cuda\n"
                  "  doctor [功能]             检查本机模型与运行环境，输出 JSON\n"
                  "  models list|status|plan|download|repair|verify|path|clean --dry-run\n"
                  "  --prepare-models          准备基础模型，缺失时自动下载\n"
                  "  -h, --help                显示帮助\n"
                  "  --version                 显示版本\n",
                  prog, prog);
}

bool parse_format(const std::string& s, OutputFormat* out) {
    if (s == "text" || s == "txt") {
        *out = OutputFormat::Text;
        return true;
    }
    if (s == "json") {
        *out = OutputFormat::Json;
        return true;
    }
    if (s == "srt") {
        *out = OutputFormat::Srt;
        return true;
    }
    if (s == "vtt") {
        *out = OutputFormat::Vtt;
        return true;
    }
    return false;
}

int run_live(const std::string& output_path, const std::string& language,
             const std::string& prompt, const std::string& model_dir,
             bool verbose, bool x_asr, bool sentences) {
#if !defined(__APPLE__)
    (void)x_asr;
    (void)sentences;
    (void)output_path;
    (void)language;
    (void)prompt;
    (void)model_dir;
    (void)verbose;
    (void)fprintf(stderr, "[ERROR] --live 当前仅支持 macOS\n");
    return 1;
#else
    try {
    if (!output_path.empty()) {
        std::error_code error;
        const auto parent = std::filesystem::absolute(output_path, error).parent_path();
        if (error || !std::filesystem::is_directory(parent, error)) {
            (void)fprintf(stderr, "[ERROR] 输出目录不可用: %s\n", output_path.c_str());
            return 4;
        }
        if (std::filesystem::exists(std::filesystem::symlink_status(output_path, error))) {
            (void)fprintf(stderr, "[ERROR] 输出文件已存在: %s\n", output_path.c_str());
            return 4;
        }
    }
    if (verbose) (void)fprintf(stderr, "[INFO] verbose 日志已启用\n");
    std::unique_ptr<Transcriber> reviewer;
    std::filesystem::path stream_path;
    const char* stream_name = X_ASR_STREAM_MODEL;
    StreamingModelKind stream_kind = StreamingModelKind::XAsr480;
    if (x_asr) {
        try {
            if (!std::getenv("ASR_X_ASR_HOME") && !prepare_profile("x-asr")) return 3;
            stream_path = x_asr_directory();
        } catch (const std::exception& error) {
            (void)fprintf(stderr, "[ERROR] %s\n", error.what());
            return 3;
        }
    } else {
        if (model_dir.empty() && !prepare_profile(language == "en" ? "native-english" : "dictation")) return 3;

        const std::filesystem::path model_path =
            model_dir.empty() ? get_default_model_path() :
                                get_default_model_path(std::filesystem::path(model_dir));
        if (!ensure_main_model(model_path)) return 3;
        const auto target = asr::inference::whisper_device("auto", std::filesystem::file_size(model_path));
        if (target.backend == Backend::CoreML && !ensure_coreml_encoder_model(model_path)) {
            (void)fprintf(stderr, "[INFO] CoreML 编码器不可用，继续使用 Metal\n");
        }

        reviewer = std::make_unique<Transcriber>(model_path.string(), language, prompt, whisper_decoder::adapter(target), false);
        if (!reviewer->prepare_decoder()) {
            (void)fprintf(stderr, "[ERROR] 复核模型初始化失败: %s\n",
                          reviewer->error_message().c_str());
            return 3;
        }

        const bool english_stream = language == "en" && english_streaming_model_ready(model_path.parent_path());
        if (language == "en" && !english_stream) {
            (void)fprintf(stderr, "[INFO] 英文流式模型未就绪，使用中英双语模型。运行 models download english-stream 可准备英文模型\n");
        }
        stream_name = english_stream ? ENGLISH_STREAMING_MODEL_DIRECTORY : STREAMING_MODEL_DIRECTORY;
        stream_kind = english_stream ? StreamingModelKind::English : StreamingModelKind::Bilingual;
        stream_path = model_path.parent_path() / stream_name;
    }
    const StreamingModel streaming_model(stream_path, prompt, stream_kind);
    std::unique_ptr<FILE, decltype(&fclose)> file(nullptr, fclose);
    if (!output_path.empty()) {
        const int descriptor = open(output_path.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0666);
        if (descriptor < 0) {
            const auto message = errno == EEXIST ? "输出文件已存在" : "无法写入输出文件";
            (void)fprintf(stderr, "[ERROR] %s: %s\n", message, output_path.c_str());
            return 4;
        }
        file.reset(fdopen(descriptor, "w"));
        if (!file) {
            close(descriptor);
            (void)fprintf(stderr, "[ERROR] 无法写入输出文件: %s\n", output_path.c_str());
            return 4;
        }
    }
    FILE* output = file ? file.get() : stdout;
    const auto write_line = [output](std::string_view line) {
        if (fwrite(line.data(), 1, line.size(), output) != line.size() || fflush(output) != 0)
            throw std::runtime_error("实时 JSONL 输出失败");
    };
    std::mutex output_mutex;
    uint64_t utterance_count = 0;
    std::atomic<int64_t> received_samples{0};
    const auto epoch = std::chrono::steady_clock::now();
    auto emit = [&](const LiveEvent& original) {
        std::lock_guard<std::mutex> lock(output_mutex);
        // IDs are consecutive from one. Final reviews can complete out of order.
        utterance_count = std::max(utterance_count, original.utterance_id);
        LiveEvent event = original;
        event.emitted_seconds =
            std::chrono::duration<double>(std::chrono::steady_clock::now() - epoch).count();
        event.received_samples = received_samples.load();
        std::ostringstream line;
        write_live_event(line, event);
        write_line(line.str());
    };
    std::ostringstream start;
    start << "{\"type\":\"run_start\",\"mode\":\"microphone\","
             "\"sample_rate\":16000,\"review_limit_seconds\":20,\"stream_model\":\""
          << stream_name << "\",\"sentence_endpoints\":" << (sentences ? "true" : "false") << "}\n";
    write_line(start.str());

    std::atomic<bool> review_cancelled{false};
    auto review = [&](const std::vector<float>& audio) {
        if (x_asr) return LiveReviewResult{"", false, "streaming_final"};
        const TranscriptionResult result = reviewer->transcribe_samples(
            audio, [&] { return review_cancelled.load(std::memory_order_relaxed); });
        if (!result.success) throw std::runtime_error(reviewer->error_message());
        return assess_live_review(result);
    };
    LiveReviewQueue review_queue(review, emit);
    StreamingTranscriber streaming(streaming_model, review_queue, emit, PreviewLevel::Original,
        sentences ? EndpointMode::ContinuousSentence : x_asr ? EndpointMode::ContinuousBilingual : EndpointMode::Restart);
    LiveCapture capture([&](const std::vector<float>& samples) {
        received_samples.fetch_add(static_cast<int64_t>(samples.size()));
        streaming.push(samples.data(), samples.size());
    });

    live_stop_requested = 0;
    std::signal(SIGINT, request_live_stop);
    const bool capture_started = capture.start();
    if (capture_started) {
        (void)fprintf(stderr, "[INFO] 正在实时转写，按 Ctrl-C 结束\n");
        while (!live_stop_requested && !capture.failed()) {
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
    }
    capture.stop();
    const auto review_deadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
    bool failed = !capture_started || capture.failed();
    auto outcome = LiveRunOutcome::Completed;
    if (failed) {
        outcome = capture.sink_failed() ? LiveRunOutcome::TranscriptionFailed
                                        : LiveRunOutcome::CaptureFailed;
        (void)fprintf(stderr, "[ERROR] %s: %s\n",
                      capture.sink_failed() ? "实时转写失败" : "实时采集失败",
                      capture.error_message().c_str());
    }
    try {
        streaming.finish();
    } catch (const std::exception& error) {
        (void)fprintf(stderr, "[ERROR] 实时转写失败: %s\n", error.what());
        if (!failed) outcome = LiveRunOutcome::TranscriptionFailed;
        failed = true;
    } catch (...) {
        (void)fprintf(stderr, "[ERROR] Live transcription failed\n");
        if (!failed) outcome = LiveRunOutcome::TranscriptionFailed;
        failed = true;
    }
    try {
        review_queue.finish_until(review_deadline);
    } catch (const std::exception& error) {
        (void)fprintf(stderr, "[ERROR] 实时复核失败: %s\n", error.what());
        if (!failed) outcome = LiveRunOutcome::ReviewFailed;
        failed = true;
    } catch (...) {
        (void)fprintf(stderr, "[ERROR] Live review failed\n");
        if (!failed) outcome = LiveRunOutcome::ReviewFailed;
        failed = true;
    }
    review_cancelled.store(true, std::memory_order_relaxed);
    std::ostringstream end;
    write_live_end(end, received_samples.load(), review_queue.pending_samples(), utterance_count, outcome);
    write_line(end.str());
    if (file && fclose(file.release()) != 0) {
        (void)fprintf(stderr, "[ERROR] 关闭实时输出文件失败: %s\n", output_path.c_str());
        failed = true;
    }
    return failed ? 4 : 0;
    } catch (const std::exception& error) {
        (void)fprintf(stderr, "[ERROR] 实时转写初始化失败: %s\n", error.what());
        return 4;
    } catch (...) {
        (void)fprintf(stderr, "[ERROR] Live transcription initialization failed\n");
        return 4;
    }
#endif
}

}  // namespace

int main(int argc, char* argv[]) try {
    if (argc >= 2 && std::string_view(argv[1]) == "hardware") {
        if (argc != 2) {
            std::fprintf(stderr, "[ERROR] Usage: asr-tool hardware\n");
            return 1;
        }
        print_hardware(asr::inference::probe_whisper_hardware());
        return 0;
    }
    if (argc >= 2 && (std::string_view(argv[1]) == "models" || std::string_view(argv[1]) == "doctor"))
        return run_model_command(argc, argv);
#ifdef ASR_FILE_TASKS
    if (argc >= 2 && (std::string_view(argv[1]) == "mcp" || std::string_view(argv[1]) == "serve"))
        return launch_agent(argc, argv);
    const char* server = std::getenv("ASR_SERVER");
    const auto first = argc > 1 ? std::string_view(argv[1]) : std::string_view{};
    bool remote = server && *server;
    for (int i = 1; i < argc; ++i) {
        const std::string_view option(argv[i]);
        if (option == "--server" || option.rfind("--server=", 0) == 0) remote = true;
        if (option == "-p" || option == "--prompt" || option == "-o" || option == "--output" ||
            option == "-l" || option == "--language" || option == "-f" || option == "--format") ++i;
    }
    if (remote && first != "--prepare-models" && !first.empty() && first != "--version" && first != "-h" && first != "--help")
        return launch_agent(argc, argv, true);
    const std::string_view subcommand = argc >= 3 ? argv[2] : "";
    const bool pcm_child = subcommand == "_live-pcm" || subcommand == "_speaker-turns" || subcommand == "_bilingual-preview";
    if (argc >= 2 && std::string_view(argv[1]) == "task" &&
        (subcommand == "run" || subcommand == "status" || subcommand == "cancel" ||
         subcommand == "result" || subcommand == "retry" || subcommand == "resume" ||
         subcommand == "list" || subcommand == "discard-progress" || pcm_child ||
         !std::filesystem::is_regular_file(argv[1]))) {
        // Only the task controller polls this flag. The PCM child must exit
        // immediately on group cancellation, including while inside inference.
        if (!pcm_child) {
            std::signal(SIGINT, request_file_cancel);
            std::signal(SIGTERM, request_file_cancel);
        }
        return asr::tasks::run_file_task_command(argc, argv, source_sha256,
            [] { return file_cancel_requested.load(std::memory_order_relaxed); });
    }
#endif
    std::string output_path;
    std::string language = "auto";
    std::string prompt;
    std::string model_dir;
    std::string format_str = "text";
    bool verbose = false;
#ifdef ASR_FILE_TASKS
    asr::tasks::FileOptions options;
#endif
    bool speakers = true;
    bool prepare_models = false;
    bool live = false;
    bool x_asr = false, sentences = false;
    bool format_explicit = false;
    std::string_view device;
    std::vector<std::string> positional_args;

    for (int i = 1; i < argc; ++i) {
        std::string arg(argv[i]);

        if (arg == "-h" || arg == "--help") {
            print_help(argv[0]);
            return 0;
        }
        if (arg == "--version") {
            (void)printf("asr-tool %s\n", ASR_VERSION);
            return 0;
        }
        if (arg == "-v" || arg == "--verbose") {
            verbose = true;
#ifdef ASR_FILE_TASKS
        } else if (arg == "--qwen") {
            options.qwen = true;
#endif
#ifdef __APPLE__
        } else if (arg == "--qwen-meeting" || arg == "--meeting") {
            options.meeting = true;
        } else if (arg == "--review") {
            options.check_facts = options.check_speakers = true;
        } else if (arg == "--check-speakers") {
            options.check_speakers = true;
        } else if (arg == "--check-facts") {
            options.check_facts = true;
#endif
#ifdef ASR_FILE_TASKS
        } else if (arg == "--whisper") {
            options.whisper = true;
#endif
        } else if (arg == "--whisper-device" && i + 1 < argc && device.empty()) {
            device = argv[++i];
            if (device != "cpu" && device != "auto" && device != "metal" && device != "cuda") {
                std::fprintf(stderr, "[ERROR] Expected --whisper-device auto|cpu|metal|cuda\n");
                return 1;
            }
#ifdef ASR_FILE_TASKS
            options.whisper = true;
#endif
        } else if (arg == "--no-speakers") {
            speakers = false;
        } else if (arg == "--prepare-models") {
            prepare_models = true;
        } else if (arg == "--live") {
            live = true;
        } else if (arg == "--sentence-endpoints") {
            sentences = true;
        } else if (arg == "--x-asr") {
            x_asr = true;
        } else if ((arg == "-o" || arg == "--output") && i + 1 < argc) {
            output_path = argv[++i];
        } else if ((arg == "-l" || arg == "--language") && i + 1 < argc) {
            language = argv[++i];
#ifdef ASR_FILE_TASKS
            options.language = language;
#endif
        } else if ((arg == "-p" || arg == "--prompt") && i + 1 < argc) {
            prompt = argv[++i];
        } else if ((arg == "-m" || arg == "--model-dir") && i + 1 < argc) {
            model_dir = argv[++i];
        } else if ((arg == "-f" || arg == "--format") && i + 1 < argc) {
            format_str = argv[++i];
            format_explicit = true;
        } else if (!arg.empty() && arg[0] != '-') {
            positional_args.push_back(arg);
        } else {
            (void)fprintf(stderr, "[ERROR] 未知选项: %s\n\n", arg.c_str());
            print_help(argv[0]);
            return 1;
        }
    }

#ifdef ASR_FILE_TASKS
    if ((live || prepare_models) && (options.qwen || options.meeting || options.whisper || options.check_facts || options.check_speakers)) {
        std::fprintf(stderr, "[ERROR] --qwen, --qwen-meeting and --whisper are file options only\n");
        return 1;
    }
    if (!live && !prepare_models) {
        options.no_speakers = !speakers;
        options.whisper = options.whisper || !model_dir.empty();
        options.prompt = prompt;
        asr::tasks::select_file_engine(options);
        if (const auto error = options.error([](const char* code) { return whisper_lang_id(code) >= 0; })) {
            std::fprintf(stderr, "[ERROR] %s\n", error->c_str());
            return 1;
        }
    }
#endif
    if (!device.empty() && (live || prepare_models)) {
        std::fprintf(stderr, "[ERROR] --whisper-device requires file transcription\n");
        return 1;
    }
    if (sentences && !x_asr) {
        std::fprintf(stderr, "[ERROR] --sentence-endpoints requires --live --x-asr\n");
        return 1;
    }
    if (x_asr && !live) {
        (void)fprintf(stderr, "[ERROR] --x-asr 仅用于 --live 中英混说实时转写\n");
        return 1;
    }
    if (x_asr && (!prompt.empty() || !model_dir.empty() || language != "auto")) {
        (void)fprintf(stderr, "[ERROR] --x-asr 自动识别中英混说，不支持指定语言、术语或 Whisper 模型目录\n");
        return 1;
    }
    if (prepare_models && live) {
        (void)fprintf(stderr, "[ERROR] --live 不能与 --prepare-models 同时使用\n");
        return 1;
    }
    if (prepare_models) {
        if (!positional_args.empty()) {
            (void)fprintf(stderr, "[ERROR] --prepare-models 不接受录音文件，请单独运行\n");
            return 1;
        }
        try {
            if (model_dir.empty()) {
                if (!prepare_profile("basic")) return 3;
                std::puts("[DONE] 基础模型已就绪");
                return 0;
            }
            for (const char* name : {"ASR_OFFLINE", "HF_HUB_OFFLINE"}) {
                const char* value = std::getenv(name);
                if (!value) continue;
                std::string mode(value);
                std::transform(mode.begin(), mode.end(), mode.begin(), [](unsigned char c) { return std::toupper(c); });
                if (mode == "1" || mode == "TRUE" || mode == "ON" || mode == "YES") {
                    std::fprintf(stderr, "[ERROR] Offline mode disables custom model downloads\n");
                    return 3;
                }
            }
            const auto model_path = get_default_model_path(model_dir);
            if (!ensure_main_model(model_path, true) ||
                !prepare_meeting_models(model_path.parent_path()) ||
                !prepare_streaming_model(model_path.parent_path())) {
                return 3;
            }
            bool english_ready = false;
            try {
                english_ready = prepare_english_streaming_model(model_path.parent_path());
            } catch (const std::exception& error) {
                (void)fprintf(stderr, "[INFO] 英文流式模型准备失败: %s\n", error.what());
            }
            if (!english_ready) {
                (void)fprintf(stderr, "[INFO] 英文流式模型未就绪，可稍后重新运行 --prepare-models\n");
            }
#if defined(ASR_USE_COREML)
            (void)ensure_coreml_encoder_model(model_path, true);
#endif
        } catch (const std::exception& error) {
            (void)fprintf(stderr, "[ERROR] Model preparation failed: %s\n", error.what());
            return 3;
        } catch (...) {
            (void)fprintf(stderr, "[ERROR] Model preparation failed; check cache permissions and free space\n");
            return 3;
        }
        (void)printf("[DONE] 基础本地模型已就绪，转写时不会联网\n");
        return 0;
    }
    if (language != "auto" && whisper_lang_id(language.c_str()) < 0
#ifdef ASR_FILE_TASKS
        && !options.qwen
#endif
    ) {
        (void)fprintf(stderr, "[ERROR] 不支持的语言: %s\n", language.c_str());
        return 1;
    }
    if (live) {
        if (!positional_args.empty()) {
            (void)fprintf(stderr, "[ERROR] --live 不接受输入文件\n");
            return 1;
        }
        if (format_str != "text" && format_str != "json") {
            (void)fprintf(stderr, "[ERROR] --live 只输出 JSONL，请不要使用字幕格式\n");
            return 1;
        }
        return run_live(output_path, language, prompt, model_dir, verbose, x_asr, sentences);
    }
    if (positional_args.size() > 1) {
        (void)fprintf(stderr, "[ERROR] 每次只支持一个输入文件\n");
        return 1;
    }
    if (positional_args.empty()) {
        (void)fprintf(stderr, "[ERROR] 缺少输入文件\n\n");
        print_help(argv[0]);
        return 1;
    }

    std::filesystem::path input_path(positional_args[0]);
    if (verbose) {
        (void)printf("[INFO] verbose 日志已启用\n");
    }

    std::error_code path_error;
    if (!std::filesystem::is_regular_file(input_path, path_error)) {
        (void)fprintf(stderr, "[ERROR] 输入必须是本地文件: %s\n",
                      input_path.string().c_str());
        return 1;
    }

    if (!format_explicit && !output_path.empty()) {
        std::string extension = std::filesystem::path(output_path).extension().string();
        if (extension == ".json") format_str = "json";
        else if (extension == ".srt") format_str = "srt";
        else if (extension == ".vtt") format_str = "vtt";
    }
    OutputFormat format = OutputFormat::Text;
    if (!parse_format(format_str, &format)) {
        (void)fprintf(stderr, "[ERROR] 不支持的输出格式: %s\n", format_str.c_str());
        return 1;
    }
#ifdef ASR_FILE_TASKS
    if (options.check_facts || options.check_speakers) {
        if (!format_explicit && output_path.empty()) format = OutputFormat::Json;
        if (format != OutputFormat::Json) {
            std::fprintf(stderr, "[ERROR] 核听提示需要 JSON 输出，请使用 -o FILE.json 或 -f json\n");
            return 1;
        }
    }
#endif
    const bool automatic_output = output_path.empty();
    if (automatic_output) {
        output_path = (input_path.parent_path() / input_path.stem()).string();
        switch (format) {
            case OutputFormat::Text: output_path += ".txt"; break;
            case OutputFormat::Json: output_path += ".json"; break;
            case OutputFormat::Srt: output_path += ".srt"; break;
            case OutputFormat::Vtt: output_path += ".vtt"; break;
        }
    }

    if (!automatic_output && std::filesystem::equivalent(input_path, output_path, path_error)) {
        (void)fprintf(stderr, "[ERROR] 输出不能覆盖原始录音: %s\n", output_path.c_str());
        return 1;
    }
    const auto output_parent = std::filesystem::absolute(output_path, path_error).parent_path();
    if (path_error) {
        (void)fprintf(stderr, "[ERROR] 无法解析输出路径: %s\n", path_error.message().c_str());
        return 4;
    }
    if (!std::filesystem::is_directory(output_parent, path_error) ||
        (!automatic_output && std::filesystem::is_directory(output_path, path_error))) {
        (void)fprintf(stderr, "[ERROR] 输出目录不存在或输出路径是目录: %s\n", output_path.c_str());
        return 4;
    }
    if (!automatic_output && std::filesystem::exists(std::filesystem::symlink_status(output_path, path_error))) {
        (void)fprintf(stderr, "[ERROR] 输出文件已存在: %s\n", output_path.c_str());
        return 4;
    }

    if (!check_ffmpeg()) {
        (void)fprintf(stderr, "\n");
        (void)fprintf(stderr, "[ERROR] FFmpeg 未安装\n");
        (void)fprintf(stderr, "\n");
#if defined(__APPLE__)
        (void)fprintf(stderr, "请安装 FFmpeg:\n");
        (void)fprintf(stderr, "  brew install ffmpeg\n");
#elif defined(_WIN32)
        (void)fprintf(stderr, "请安装 FFmpeg:\n");
        (void)fprintf(stderr, "  choco install ffmpeg\n");
        (void)fprintf(stderr, "  或: winget install ffmpeg\n");
#else
        (void)fprintf(stderr, "请安装 FFmpeg:\n");
        (void)fprintf(stderr, "  sudo apt install ffmpeg\n");
#endif
        (void)fprintf(stderr, "\n");
        return 2;
    }

    CancellationCheck cancelled;
#ifdef ASR_FILE_TASKS
    std::signal(SIGINT, request_file_cancel);
    std::signal(SIGTERM, request_file_cancel);
#ifdef _WIN32
    cancelled = [] { return file_cancel_requested.load(std::memory_order_relaxed); };
#else
    // A task worker retains the lease after its controller dies until cancellation completes.
    pid_t task_parent = 0;
    if (const char* value = std::getenv("ASR_INTERNAL_TASK_PARENT_PID")) {
        char* end = nullptr;
        errno = 0;
        const long parsed = std::strtol(value, &end, 10);
        if (errno == 0 && end != value && *end == '\0' && parsed > 1 &&
            parsed <= std::numeric_limits<pid_t>::max()) {
            task_parent = static_cast<pid_t>(parsed);
        }
    }
    cancelled = [task_parent] {
        return file_cancel_requested.load(std::memory_order_relaxed) ||
               (task_parent != 0 && getppid() != task_parent);
    };
#endif
    if (options.qwen || options.meeting) {
        std::printf("[INFO] Qwen3-ASR (%s)\n", options.effective_language().c_str());
        return asr::tasks::transcribe_to_file(input_path, options, format, output_path,
            automatic_output ? OutputDestination::NextAvailable : OutputDestination::Exact,
            source_sha256, cancelled);
    }
#endif

    std::filesystem::path model_path;
    if (!model_dir.empty()) {
        const std::filesystem::path model_dir_path(model_dir);
        std::error_code ec;
        if (std::filesystem::exists(model_dir_path, ec) && !ec &&
            !std::filesystem::is_directory(model_dir_path, ec)) {
            (void)fprintf(stderr, "[ERROR] --model-dir 不是目录: %s\n",
                          model_dir_path.string().c_str());
            return 1;
        }
        model_path = get_default_model_path(model_dir_path);
    } else {
        if (!prepare_profile(speakers ? "native-meeting" : "native")) return 3;
        model_path = get_default_model_path();
    }

    if (!ensure_main_model(model_path)) {
        return 3;
    }
    const auto target = asr::inference::whisper_device(device.empty() ? "auto" : device,
                                                       std::filesystem::file_size(model_path));
#ifdef __APPLE__
    if (target.backend == Backend::CoreML && !ensure_coreml_encoder_model(model_path)) {
        (void)fprintf(stderr, "[INFO] CoreML 编码器不可用，继续使用 Metal\n");
    }
#endif

    (void)printf("[INFO] 模型路径: %s\n", model_path.string().c_str());
    (void)printf("[INFO] 输出格式: %s\n", format_str.c_str());
    if (language != "auto") {
        (void)printf("[INFO] 强制语言: %s\n", language.c_str());
    }
    if (!prompt.empty()) {
        (void)printf("[INFO] Prompt: %s\n", prompt.c_str());
    }
    // Task workers redirect stdout to stderr, where model initialization also logs.
    // Flush the complete prompt before that logging starts.
    (void)fflush(stdout);

    check_cancelled(cancelled);
    Transcriber transcriber(model_path.string(), language, prompt, whisper_decoder::adapter(target), speakers);
    check_cancelled(cancelled);
    if (!transcriber.is_ready()) {
        (void)fprintf(stderr, "[ERROR] 转写器初始化失败: %s\n",
                      transcriber.error_message().c_str());
        return 3;
    }

#ifdef ASR_FILE_TASKS
    std::string source_hash;
    if (format == OutputFormat::Json) {
        source_hash = source_sha256(input_path, cancelled);
        if (source_hash.empty()) {
            (void)fprintf(stderr, "[ERROR] 无法读取原录音以生成引用\n");
            return 4;
        }
    }
#endif
    TranscriptionProgressSink progress;
    std::filesystem::path scratch_directory;
#ifdef ASR_FILE_TASKS
#ifdef _WIN32
    if (std::filesystem::u8path(output_path).filename() == "transcript.json") {
#else
    if (task_parent != 0 && task_parent == getppid()) {
#endif
        progress = asr::tasks::task_progress_sink(output_path);
        // Keep worker PCM under the controller's staging directory so a
        // forced cancellation can remove it even if the worker cannot unwind.
        if (progress) scratch_directory = std::filesystem::path(output_path).parent_path();
    }
#endif
    TranscriptionResult result = transcriber.transcribe(input_path, cancelled, progress, scratch_directory);
    if (!transcriber.is_ready()) {
        (void)fprintf(stderr, "[ERROR] 转写器初始化失败: %s\n",
                      transcriber.error_message().c_str());
        return 3;
    }
    if (!result.success) {
        (void)fprintf(stderr, "[ERROR] 转写失败: %s\n", transcriber.error_message().c_str());
        return 4;
    }

#ifdef ASR_FILE_TASKS
    if (!source_hash.empty()) {
        if (source_sha256(input_path, cancelled) != source_hash) {
            (void)fprintf(stderr, "[ERROR] 原录音在转写期间发生变更，请重新转写\n");
            return 4;
        }
        result.source_sha256 = std::move(source_hash);
    }
#endif
    const auto destination = automatic_output ? OutputDestination::NextAvailable : OutputDestination::Exact;
    if (!write_output(result, format, output_path, destination, cancelled)) {
        return 4;
    }

    (void)printf("[INFO] 转写完成: %zu 个片段, 时长 %.1f 秒\n",
                 result.segments.size(), result.duration_seconds);
    if (!result.language.empty()) {
        (void)printf("[INFO] 检测语言: %s\n", result.language.c_str());
    }

    // 使用 _Exit 避免 ggml-metal 退出时的断言问题
    (void)fflush(nullptr);
    _Exit(0);
} catch (const OperationCancelled&) {
    (void)fprintf(stderr, "[INFO] 文件转写已取消\n");
    return 130;
} catch (const std::exception& error) {
    (void)fprintf(stderr, "[ERROR] %s\n", error.what());
    return 4;
} catch (...) {
    (void)fprintf(stderr, "[ERROR] Operation failed; check input paths, permissions, and local models\n");
    return 4;
}
