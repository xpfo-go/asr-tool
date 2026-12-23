#include "src/apps/engine/progress.hpp"
#include "src/contracts/native/json_string.hpp"
#include "src/apps/engine/file_task_runner.hpp"
#include "src/adapters/platform/worker_process.hpp"
#include "src/adapters/platform/runtime_paths.hpp"
#include "src/adapters/persistence/sqlite/file_task_store.hpp"
#include "src/domains/transcripts/text.hpp"
#include "src/domains/models/model_manager.hpp"
#include "src/domains/transcripts/output.hpp"
#include "src/adapters/platform/temporary_directory.hpp"

#include <algorithm>
#include <cerrno>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string_view>
#include <system_error>
#include <thread>
#include <chrono>
#ifdef _WIN32
#include "src/adapters/platform/windows_task_directory.hpp"
#else
#include <fcntl.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#endif

namespace asr::tasks {
namespace {

using Clock = std::chrono::steady_clock;

bool is_staging_name(const std::filesystem::path& path) {
    return path.filename() == path && path.string().rfind(".asr-tool-", 0) == 0;
}

std::filesystem::path require_safe_task_parent(const std::filesystem::path& parent) {
    std::error_code error;
    const auto canonical = std::filesystem::canonical(parent, error);
    if (error) throw std::system_error(error, "Resolve task directory parent");

#ifndef _WIN32
    auto check_directory = [](const std::filesystem::path& path) {
        struct stat info{};
        if (lstat(path.c_str(), &info) != 0 || !S_ISDIR(info.st_mode))
            throw std::runtime_error("The task directory parent must be a stable directory");
        if (info.st_uid != 0 && info.st_uid != getuid())
            throw std::runtime_error("The task directory parent must be owned by root or the current user");
        const bool writable_by_others = (info.st_mode & 0022) != 0;
        const bool protected_by_sticky_bit = (info.st_mode & S_ISVTX) != 0;
        if (writable_by_others && !protected_by_sticky_bit)
            throw std::runtime_error("The task directory parent must not be writable by other users");
    };

    auto current = canonical.root_path();
    if (current.empty()) throw std::runtime_error("The task directory parent must be absolute");
    check_directory(current);
    for (const auto& component : canonical.relative_path()) {
        current /= component;
        check_directory(current);
    }
#endif
    return canonical;
}

void clean_staging(FileTaskStore& store, const std::filesystem::path& directory) {
    for (const auto& [id, name] : store.staging()) {
        const std::filesystem::path relative(name);
        if (!is_staging_name(relative)) {
            std::cerr << "[WARN] Invalid task staging entry for " << id << '\n';
            continue;
        }
        const auto path = directory / relative;
        std::error_code error;
        const auto status = std::filesystem::symlink_status(path, error);
        if (error && error != std::errc::no_such_file_or_directory) {
            std::cerr << "[WARN] Cannot inspect task staging for " << id << ": " << error.message() << '\n';
            continue;
        }
        if (std::filesystem::exists(status) && !std::filesystem::is_directory(status)) {
            std::cerr << "[WARN] Unexpected task staging entry for " << id << '\n';
            continue;
        }
        if (std::filesystem::exists(status)) std::filesystem::remove_all(path, error);
        if (error && error != std::errc::no_such_file_or_directory) {
            std::cerr << "[WARN] Cannot remove task staging for " << id << ": " << error.message() << '\n';
            continue;
        }
        store.forget_staging(id);
    }
}

std::filesystem::path task_directory() {
    std::filesystem::path directory;
#ifdef _WIN32
    if (const auto* configured = _wgetenv(L"ASR_TASK_DIRECTORY"); configured && *configured) {
#else
    if (const auto* configured = std::getenv("ASR_TASK_DIRECTORY"); configured && *configured) {
#endif
        directory = configured;
    } else if (const auto project = asr::runtime::development_root(); !project.empty()) {
        directory = project / "build/user-data/tasks";
    } else {
#ifdef _WIN32
        const auto* home = _wgetenv(L"LOCALAPPDATA");
        if (!home || !*home) throw std::runtime_error("LOCALAPPDATA is unavailable");
        directory = std::filesystem::path(home) / "asr-tool/tasks";
#else
        const auto* home = std::getenv("HOME");
        if (!home || !*home) throw std::runtime_error("HOME is unavailable");
#ifdef __APPLE__
        directory = std::filesystem::path(home) / "Library/Application Support/asr-tool";
#else
        const auto* data = std::getenv("XDG_DATA_HOME");
        directory = (data && *data && std::filesystem::path(data).is_absolute()
                    ? std::filesystem::path(data) : std::filesystem::path(home) / ".local/share") / "asr-tool";
#endif
#endif
    }
    if (!directory.is_absolute()) throw std::runtime_error("The task directory must be absolute");
    directory = directory.lexically_normal();
    const auto name = directory.filename();
    if (name.empty() || name == "." || name == "..")
        throw std::runtime_error("The task directory must name a private child directory");
    const auto parent = directory.parent_path();
    if (!parent.empty()) {
        std::error_code error;
        if (!std::filesystem::is_directory(parent, error) &&
            !std::filesystem::create_directories(parent, error) && error) {
            throw std::system_error(error, "Create task directory parents");
        }
        if (error) throw std::system_error(error, "Inspect task directory parent");
        directory = require_safe_task_parent(parent) / name;
    }
#ifdef _WIN32
    windows::private_directory(directory);
#else
    if (mkdir(directory.c_str(), 0700) != 0 && errno != EEXIST)
        throw std::system_error(errno, std::generic_category(), "Create private task directory");
    struct stat info{};
    if (lstat(directory.c_str(), &info) != 0 || !S_ISDIR(info.st_mode) ||
        info.st_uid != getuid() || (info.st_mode & 0077) != 0)
        throw std::runtime_error("The task directory must be private and owned by the current user");
#endif
    return directory;
}

const char* state_name(FileTaskState state) {
    switch (state) {
        case FileTaskState::Queued: return "queued";
        case FileTaskState::Running: return "running";
        case FileTaskState::Succeeded: return "succeeded";
        case FileTaskState::Failed: return "failed";
        case FileTaskState::Cancelled: return "cancelled";
    }
    throw std::logic_error("Unknown file task state");
}

const char* phase_name(TranscriptionPhase phase) {
    switch (phase) {
        case TranscriptionPhase::CheckingFacts: return "checking_facts";
        case TranscriptionPhase::Preparing: return "preparing";
        case TranscriptionPhase::AnalyzingSpeakers: return "analyzing_speakers";
        case TranscriptionPhase::Transcribing: return "transcribing";
        case TranscriptionPhase::Reviewing: return "reviewing";
    }
    throw std::logic_error("Unknown transcription phase");
}

std::optional<TranscriptionProgress> read_progress(const std::filesystem::path& staging) {
    std::ifstream snapshot(staging / "progress");
    std::string phase;
    long long completed = 0, total = 0;
    if (!(snapshot >> phase >> completed >> total) || completed < 0 || total < 1 || completed > total)
        return std::nullopt;
    TranscriptionPhase parsed_phase;
    if (phase == "checking_facts") parsed_phase = TranscriptionPhase::CheckingFacts;
    else if (phase == "preparing") parsed_phase = TranscriptionPhase::Preparing;
    else if (phase == "analyzing_speakers") parsed_phase = TranscriptionPhase::AnalyzingSpeakers;
    else if (phase == "transcribing") parsed_phase = TranscriptionPhase::Transcribing;
    else if (phase == "reviewing") parsed_phase = TranscriptionPhase::Reviewing;
    else return std::nullopt;
    return TranscriptionProgress{parsed_phase, static_cast<std::size_t>(completed), static_cast<std::size_t>(total)};
}

std::optional<TranscriptionProgress> read_task_progress(FileTaskStore& store,
                                                       const std::filesystem::path& directory,
                                                       const FileTask& task) {
    if (task.state != FileTaskState::Running) return std::nullopt;
    const auto staging = store.staging_name(task.id);
    if (!staging || !is_staging_name(*staging)) return std::nullopt;
    return read_progress(directory / *staging);
}

// Only these fixed diagnostics cross the process boundary. Never relay worker stderr.
struct ModelFailure {
    int status;
    const char* reason;
    const char* hint;
};

constexpr ModelFailure model_failures[] = {
    {40, "offline_cache_miss", "Offline mode is on. Check cached weights and runtime on the inference host."},
    {41, "insufficient_space", "Check free space on the inference host with asr-tool doctor --json."},
    {42, "model_download_failed", "Check access to the model source on the inference host, then retry."},
    {43, "model_verification_failed", "Check model files with asr-tool models verify on the inference host."},
    {44, "model_cache_access_denied", "Check permissions on the inference host with asr-tool models path."},
    {45, "model_runtime_unavailable", "Check uv and the inference runtime with asr-tool doctor --json."},
};

const ModelFailure* model_failure(const std::string& reason) {
    for (const auto& failure : model_failures)
        if (reason == failure.reason) return &failure;
    return nullptr;
}

void print_status(const FileTask& task, const std::optional<TranscriptionProgress>& progress = {}) {
    // IDs are generated by the store. Error codes written by this worker are fixed literals.
    std::cout << "{\"id\":\"" << task.id << "\",\"state\":\"" << state_name(task.state)
              << "\",\"attempt\":" << task.attempt;
    if (task.previous_id) std::cout << ",\"previous_id\":\"" << *task.previous_id << '"';
    if (task.error_code) {
        std::cout << ",\"error_code\":";
        if (const auto* failure = model_failure(*task.error_code)) {
            write_json_string(std::cout, task.qwen ? "qwen_unavailable" : "model_unavailable");
            std::cout << ",\"reason\":";
            write_json_string(std::cout, failure->reason);
            std::cout << ",\"hint\":";
            write_json_string(std::cout, failure->hint);
        } else {
            write_json_string(std::cout, *task.error_code);
        }
    }
    if (progress) {
        std::cout << ",\"progress\":{\"phase\":\"" << phase_name(progress->phase)
                  << "\",\"completed\":" << progress->completed << ",\"total\":" << progress->total << '}';
    }
    std::cout << '}' << std::endl;
}

bool task_output_written(const std::string& id) {
    if (std::cout.flush()) return true;
    std::cerr << "[ERROR] 无法完整写入 stdout，请检查输出位置和可用空间。任务 ID: " << id << '\n';
    return false;
}

// Retries on the same lineage run under one worker lease. Independent
// submissions of the same recording must never share private partial text.
std::filesystem::path resume_path(FileTaskStore& store, const std::filesystem::path& directory, FileTask task) {
    while (task.previous_id) {
        auto parent = store.find(*task.previous_id);
        if (!parent || parent->attempt != task.attempt - 1 ||
            parent->request.source_sha256 != task.request.source_sha256) return {};
        task = std::move(*parent);
    }
    if (task.id.size() != 32 || task.id.find_first_not_of("0123456789abcdef") != std::string::npos) return {};
    return directory / ("resume-" + task.id + ".json");
}

std::vector<std::string> worker_arguments(const FileTask& task, const std::filesystem::path& target,
                                          const std::filesystem::path& checkpoint, int& failure) {
    const auto executable = asr::runtime::executable_path().u8string();
    if (executable.empty()) throw std::runtime_error("Cannot locate the transcription executable");
    if (task.qwen && task.transformers) {
        const auto script = asr::runtime::model_resources() / "portable_qwen.py";
#ifdef _WIN32
        const auto python = "python";
#else
        const auto python = "python3";
#endif
        std::vector<std::string> args{python, "-X", "utf8", "-E", "-s", "-B", script.u8string(), executable,
            task.request.source_path, "-o", target.u8string(), "--language", task.request.language};
        if (task.fast) args.emplace_back("--fast");
        if (task.accurate) args.emplace_back("--accurate");
        if (!checkpoint.empty()) {
            args.emplace_back("--checkpoint");
            args.push_back(checkpoint.u8string());
        }
        return args;
    }
    if (task.qwen) {
#ifdef __APPLE__
        bool speakers = task.speakers;
        bool facts = task.check_facts;
        bool alignment = !task.fast;
        bool overlap = true;
        const auto* home_key = task.fast ? "ASR_QWEN_LIVE_HOME" : "ASR_QWEN_HOME";
        if (!std::getenv(home_key)) {
            // A failed optional download must never hide a verified recognizer.
            if (!prepare_profile(task.fast ? "live-qwen" : "qwen", &failure)) return {};
            alignment = !task.fast && prepare_profile("aligner");
            speakers = speakers && alignment && prepare_profile("speaker") && prepare_profile("segments");
            if (speakers) overlap = prepare_profile("overlap");
            if (facts && !prepare_profile("native")) facts = false;
            if (task.request.language == "zh-en" && !prepare_profile("stream", &failure)) return {};
        }
        // Paths come from local installation only, never from the recording or MCP.
        const char* configured = std::getenv(home_key);
        const char* home = std::getenv("HOME");
        const std::filesystem::path root = configured && *configured ? std::filesystem::path(configured) :
            std::filesystem::path(home ? home : "") / "Library/Application Support/asr-tool/qwen";
        const auto python = root / "venv/bin/python";
        const auto worker = root / "asr/qwen_task.py";
        facts = facts && std::filesystem::is_regular_file(root / "asr/fact_review.py");
        speakers = speakers && std::filesystem::is_regular_file(root / "asr/speaker_draft.py")
                            && std::filesystem::is_regular_file(root / "aligner/model.safetensors");
        if (!root.is_absolute() || access(python.c_str(), X_OK) != 0 ||
            !std::filesystem::is_regular_file(worker) ||
            (task.request.language == "zh-en" && !std::filesystem::is_regular_file(root / "asr/bilingual.py")) ||
            !std::filesystem::is_regular_file(root / "model/model.safetensors")) {
            std::cerr << "[ERROR] Qwen file recognition is not configured. Run asr-tool doctor transcription\n";
            return {};
        }
        std::vector<std::string> args{"/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                python.string(), "-E", "-s", "-B", worker.string(), task.request.source_path,
                "-m", (root / "model").string(), "-o", target.u8string(), "--language",
                task.request.language == "zh" ? "Chinese" : task.request.language == "en" ? "English" : "auto"};
        if (!checkpoint.empty() && std::filesystem::is_regular_file(root / "asr/window_resume.py")) {
            args.emplace_back("--checkpoint");
            args.push_back(checkpoint.string());
        }
        if (!alignment) args.emplace_back("--missing-alignment");
        if (!overlap) args.emplace_back("--missing-overlap");
        if (task.speakers && !speakers) args.emplace_back("--missing-speakers");
        if (task.check_facts && !facts) args.emplace_back("--missing-facts");
        if (task.check_speakers) args.emplace_back("--check-speakers");
        if (facts) {
            args.emplace_back("--fact-worker");
            args.push_back(executable);
        }
        if (task.request.language == "zh-en") {
            args.emplace_back("--bilingual-worker");
            args.push_back(executable);
        }
        if (speakers) {
            args.emplace_back("--speaker-worker");
            args.push_back(executable);
        }
        return args;
#else
        throw std::logic_error("MLX requires macOS");
#endif
    }
    std::vector<std::string> args{executable, task.request.source_path, "--whisper", "-o", target.u8string()};
    if (!task.speakers) args.emplace_back("--no-speakers");
    if (!task.request.prompt.empty()) {
        args.emplace_back("-p");
        args.push_back(task.request.prompt);
    }
    if (task.request.language != "auto") {
        args.emplace_back("-l");
        args.push_back(task.request.language);
    }
    return args;
}

int wait_for_worker(Worker pid, FileTaskStore& store, const std::string& id,
                    const CancellationCheck& cancelled, const std::filesystem::path& progress_directory, bool direct) {
    const auto console = asr::ui::console_progress();
    std::optional<TranscriptionProgress> last_progress;
    const auto emit_progress = [&](const FileTask& task) {
        if (task.state != FileTaskState::Running || progress_directory.empty()) return;
        const auto current = read_progress(progress_directory);
        if (current && (!last_progress || current->phase != last_progress->phase ||
                        current->completed != last_progress->completed || current->total != last_progress->total)) {
            if (direct) console(*current);
            else print_status(task, current);
            last_progress = current;
        }
    };
    std::optional<Clock::time_point> deadline;
#ifndef _WIN32
    int status = 0;
#endif
    try {
        while (true) {
#ifdef _WIN32
            if (const auto code = pid.wait(0)) {
                if (!progress_directory.empty() && !cancelled()) emit_progress(store.find(id).value());
                return *code;
            }
#else
            const auto waited = waitpid(pid, &status, WNOHANG);
            if (waited == pid) {
                if (!progress_directory.empty() && !cancelled()) emit_progress(store.find(id).value());
                return WIFEXITED(status) ? WEXITSTATUS(status) : 4;
            }
            if (waited < 0) {
                if (errno == EINTR) continue;
                throw std::system_error(errno, std::generic_category(), "Wait for transcription worker");
            }
#endif
            if (!deadline) {
                if (cancelled()) store.cancel(id);
                const auto current = store.find(id).value();
                if (current.state == FileTaskState::Cancelled) {
#ifdef _WIN32
                    pid.terminate();
#else
                    kill(current.qwen ? -pid : pid, SIGTERM);
#endif
                    deadline = Clock::now() + std::chrono::seconds(3);
                } else {
                    emit_progress(current);
                }
            } else if (Clock::now() >= *deadline) {
#ifndef _WIN32
                kill(-pid, SIGKILL);
#endif
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
    } catch (...) {
#ifndef _WIN32
        kill(-pid, SIGKILL);
        while (waitpid(pid, &status, 0) == -1 && errno == EINTR) {}
#endif
        throw;
    }
}

std::string checked_source(const std::filesystem::path& path, SourceFingerprint fingerprint,
                           const CancellationCheck& cancelled) {
    if (!std::filesystem::is_regular_file(path)) throw std::runtime_error("Expected a regular local audio file");
    const auto hash = fingerprint(path, cancelled);
    if (hash.empty()) throw std::runtime_error("Cannot read the original recording");
    return hash;
}

void publish_draft(FileTaskStore& store, const std::string& id, const std::filesystem::path& target) {
    std::ifstream file(target, std::ios::binary);
    const std::string transcript((std::istreambuf_iterator<char>(file)), {});
    file.close();
    if (!file || !valid_utf8(transcript)) {
        store.fail(id, "invalid_result_or_source_changed");
        return;
    }
    // The private staging directory is discarded on every exit. Release the
    // worker's copy before SQLite needs space for the same draft and journal.
    std::error_code ignored;
    std::filesystem::remove(target, ignored);
    try {
        if (store.publish(id, transcript)) return;
    } catch (const std::runtime_error& error) {
        // A rolled-back result can still leave room for a small status update.
        std::cerr << "[ERROR] Cannot store transcript: " << error.what() << '\n';
        store.fail(id, "result_storage_failed");
        return;
    }
    store.fail(id, "invalid_result_or_source_changed");
}

int execute(FileTaskStore& store, const std::filesystem::path& directory, const std::string& id,
            const WorkerLease& lease, const CancellationCheck& cancelled, bool stream_progress, bool direct) {
    const auto task = store.find(id).value();
    if (!direct) print_status(task);
    if (!direct && !task_output_written(id)) {
        // The caller never received a usable ID for monitoring or cancellation.
        store.cancel(id);
        return 4;
    }
    try {
        if (cancelled()) store.cancel(id);
        const auto qwen_settings = task.transformers ? R"({"entry":"qwen-transformers","format":"json"})"
                                                       : R"({"entry":"qwen-mlx","format":"json"})";
        if (store.start(id, task.qwen ? qwen_settings :
                                       R"({"entry":"asr-tool","format":"json"})")) {
            TemporaryDirectory staging(directory);
            store.remember_staging(id, staging.path().filename().string());
            const auto target = staging.path() / "transcript.json";
            const auto checkpoint = task.qwen && !direct ? resume_path(store, directory, task) : std::filesystem::path{};
            int preparation = 3;
            auto args = worker_arguments(task, target, checkpoint, preparation);
            const auto status = args.empty() ? preparation :
                wait_for_worker(start_transcriber(std::move(args), lease), store, id, cancelled,
                (stream_progress || direct) ? staging.path() : std::filesystem::path{}, direct);
            if (cancelled() || status == 130) store.cancel(id);
            if (status == 0 && store.find(id).value().state == FileTaskState::Running) {
                publish_draft(store, id, target);
                std::error_code cleanup;
                if (!checkpoint.empty() && store.find(id)->state == FileTaskState::Succeeded &&
                    !std::filesystem::remove(checkpoint, cleanup) && cleanup)
                    std::cerr << "[WARN] Could not remove completed task checkpoint\n";
            } else if (status != 0) {
                const auto failure = std::find_if(std::begin(model_failures), std::end(model_failures),
                    [status](const auto& item) { return item.status == status; });
                store.fail(id, failure != std::end(model_failures) ? failure->reason :
                               task.qwen && status == 3 ? "qwen_unavailable" :
                               task.qwen && status == 5 ? "multiple_audio_tracks" :
                               task.qwen && status == 6 ? "unsupported_audio_timeline" :
                               task.qwen && status == 7 ? "ffmpeg_unavailable" :
                               task.qwen && status == 8 ? "incomplete_audio" :
                               task.qwen && status == 9 ? "result_storage_failed" :
                               status == 2 ? "ffmpeg_unavailable" :
                               status == 3 ? "model_unavailable" : "transcription_failed");
            }
        }
    } catch (...) {
        store.fail(id, "worker_error");
        throw;
    }
    const auto final = store.find(id).value();
    if (!direct) {
        print_status(final);
        if (!task_output_written(id)) return 4;
    } else if (final.error_code) {
        std::cerr << "[ERROR] " << *final.error_code << '\n';
        if (const auto* failure = model_failure(*final.error_code)) {
            std::cerr << failure->hint << '\n';
            return 3;
        }
        if (*final.error_code == "qwen_unavailable") return 3;
        if (*final.error_code == "ffmpeg_unavailable") return 2;
    }
    if (final.state == FileTaskState::Succeeded) return 0;
    return final.state == FileTaskState::Cancelled ? 130 : 4;
}

}  // namespace

TranscriptionProgressSink task_progress_sink(const std::filesystem::path& task_output) {
    const auto staging = task_output.parent_path();
    if (!is_staging_name(staging.filename()) || staging.parent_path() != task_directory())
        return {};
    const bool checking = task_output.filename() == "facts.json";
    if (!checking && task_output.filename() != "transcript.json") return {};
    return [staging, checking, enabled = true](TranscriptionProgress progress) mutable {
        if (!enabled) return;
        if (checking) {
            if (progress.phase != TranscriptionPhase::Transcribing) return;
            progress.phase = TranscriptionPhase::CheckingFacts;
        }
        const auto draft = staging / "progress.tmp";
        std::ofstream stream(draft);
        stream << phase_name(progress.phase) << ' ' << progress.completed << ' ' << progress.total << '\n';
        stream.close();
        std::error_code error;
        if (stream) std::filesystem::rename(draft, staging / "progress", error);
        if (!stream || error) {
            enabled = false;
            std::cerr << "[WARN] Could not update file task progress\n";
        }
    };
}

// Direct exports share the sandbox, validation and cancellation of task runs.
// An in-memory store keeps direct recordings out of the user's task history.
int transcribe_to_file(const std::filesystem::path& input, const FileOptions& options, OutputFormat format,
                       const std::filesystem::path& output, OutputDestination destination,
                       SourceFingerprint fingerprint, const CancellationCheck& cancelled) {
    const auto source = std::filesystem::canonical(input);
    const auto digest = checked_source(source, fingerprint, cancelled);
    TemporaryDirectory scratch(std::filesystem::temp_directory_path());
    WorkerLease lease(scratch.path() / "worker.lock");
    FileTaskStore store(":memory:");
    const auto id = store.submit({source.u8string(), digest, options.settings_json(),
                                  options.prompt, options.effective_language()});
    const auto status = execute(store, scratch.path(), id, lease, cancelled, false, true);
    if (status != 0) return status;
    if (checked_source(source, fingerprint, cancelled) != digest)
        throw std::runtime_error("Recording changed during transcription");
    if (format == OutputFormat::Json) {
        const auto document = store.result(id);
        return document && write_transcript_json(*document, output, destination, cancelled) ? 0 : 4;
    }
    const auto transcript = store.subtitle_result(id);
    return transcript && write_output(*transcript, format, output, destination, cancelled) ? 0 : 4;
}

int run_file_task(const std::string& operation, const std::string& argument, const FileOptions& options,
                  bool stream_progress, OutputFormat result_format, SourceFingerprint fingerprint,
                  const CancellationCheck& cancelled) {
    const bool run = operation == "run";
    const auto directory = task_directory();
    FileTaskStore store(directory / "tasks.sqlite3");
    auto current = [&](const std::string& id) {
        auto task = store.find(id);
        if (!task) throw std::runtime_error("Unknown task ID");
        if (task->state == FileTaskState::Running && !worker_is_active(directory / "worker.lock")) {
            // Refresh after probing the lease in case publication won the race.
            task = store.find(id);
            if (task->state == FileTaskState::Running) {
                if (operation == "cancel") store.fail(id, "interrupted");
                task->state = FileTaskState::Failed;
                task->error_code = "interrupted";
            }
        }
        return *task;
    };
    if (operation == "match") {
        const auto input = std::filesystem::canonical(std::filesystem::u8path(argument));
        const auto hash = checked_source(input, fingerprint, cancelled);
        const auto id = store.matching({input.u8string(), hash, options.settings_json(), options.prompt,
                                        options.effective_language()});
        if (id) print_status(current(*id));
        return std::cout.flush() ? 0 : 4;
    }
    if (operation == "catalog") {
        // Only this explicit local command exposes paths. Keep task list and MCP unchanged.
        for (const auto& id : store.recent(true)) {
            const auto task = current(id);
            std::cout << "{\"id\":\"" << id << "\",\"state\":\"" << state_name(task.state)
                      << "\",\"path\":";
            write_json_string(std::cout, task.request.source_path);
            std::cout << "}" << std::endl;
        }
        return std::cout.flush() ? 0 : 4;
    }
    if (operation == "list") {
        for (const auto& id : store.recent()) {
            const auto task = current(id);
            print_status(task, read_task_progress(store, directory, task));
        }
        return std::cout.flush() ? 0 : 4;
    }
    if (operation == "discard-progress") {
        WorkerLease lease(directory / "worker.lock");
        const auto task = store.find(argument);
        if (!task) throw std::runtime_error("Unknown task ID");
        const auto path = resume_path(store, directory, *task);
        if (path.empty()) throw std::runtime_error("Invalid task lineage");
        std::filesystem::remove(path);
        return 0;
    }
    if (run || operation == "retry") {
        WorkerLease lease(directory / "worker.lock");
        clean_staging(store, directory);
        store.mark_interrupted();
        if (run) {
            const auto input = std::filesystem::canonical(std::filesystem::u8path(argument));
            const auto hash = checked_source(input, fingerprint, cancelled);
            const FileTaskRequest request{input.u8string(), hash, options.settings_json(),
                                          options.prompt, options.effective_language()};
            return execute(store, directory, store.submit(request), lease, cancelled, stream_progress, false);
        }
        const auto original = store.find(argument);
        if (!original) throw std::runtime_error("Unknown task ID");
        const auto hash = checked_source(std::filesystem::u8path(original->request.source_path), fingerprint, cancelled);
        if (retire_unclaimed(*original, hash)) {
            // The exclusive lease proves that this command's predecessor is no longer running.
            // Retire its unclaimed attempt before creating the normal retry lineage.
            store.cancel(argument);
        }
        const auto retry = store.retry(argument, hash);
        if (!retry) throw std::runtime_error("The task is not terminal or the original recording has changed");
        return execute(store, directory, *retry, lease, cancelled, stream_progress, false);
    }
    const auto task = current(argument);
    if (operation == "result") {
        if (result_format != OutputFormat::Json) {
            const auto transcript = store.subtitle_result(argument);
            if (!transcript) throw std::runtime_error("No published transcript for this task");
            return write_output(*transcript, result_format, {}, OutputDestination::Exact, cancelled) ? 0 : 4;
        }
        const auto result = store.result(argument);
        if (!result) throw std::runtime_error("No published transcript for this task");
        if (!valid_utf8(*result)) throw std::runtime_error("Published JSON contains invalid UTF-8; retry the task");
        std::cout << *result;
    } else if (operation == "cancel") {
        store.cancel(argument);
        print_status(store.find(argument).value());
    } else {
        print_status(task, read_task_progress(store, directory, task));
    }
    return task_output_written(argument) ? 0 : 4;
}

}  // namespace asr::tasks
