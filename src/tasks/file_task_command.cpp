#include "tasks/file_task_command.hpp"

#include "tasks/file_task_store.hpp"
#include "meeting.hpp"
#include "output.hpp"
#include "temporary_directory.hpp"

#include <whisper.h>

#include <cerrno>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string_view>
#include <system_error>
#include <thread>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <spawn.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;

namespace asr::tasks {
namespace {

using Clock = std::chrono::steady_clock;
constexpr auto speakers_enabled = R"({"speakers":true})";
constexpr auto speakers_disabled = R"({"speakers":false})";

class WorkerLease {
public:
    explicit WorkerLease(const std::filesystem::path& path) {
        fd_ = open(path.c_str(), O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
        if (fd_ < 0) throw std::system_error(errno, std::generic_category(), "Open task worker lease");
        if (flock(fd_, LOCK_EX | LOCK_NB) != 0) {
            const int error = errno;
            close(fd_);
            if (error == EWOULDBLOCK) throw std::runtime_error("A file task is already executing");
            throw std::system_error(error, std::generic_category(), "Acquire task worker lease");
        }
    }
    ~WorkerLease() { close(fd_); }
    WorkerLease(const WorkerLease&) = delete;
    WorkerLease& operator=(const WorkerLease&) = delete;
    int descriptor() const { return fd_; }

private:
    int fd_;
};

bool worker_is_active(const std::filesystem::path& path) {
    const int fd = open(path.c_str(), O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) throw std::system_error(errno, std::generic_category(), "Open task worker lease");
    if (flock(fd, LOCK_SH | LOCK_NB) == 0) {
        close(fd);
        return false;
    }
    const int error = errno;
    close(fd);
    if (error == EWOULDBLOCK) return true;
    throw std::system_error(error, std::generic_category(), "Inspect task worker lease");
}

bool is_staging_name(const std::filesystem::path& path) {
    return path.filename() == path && path.string().rfind(".asr-tool-", 0) == 0;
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
    if (const auto* configured = std::getenv("ASR_TASK_DIRECTORY"); configured && *configured) {
        directory = configured;
    } else {
        const auto* home = std::getenv("HOME");
        if (!home || !*home) throw std::runtime_error("HOME is unavailable");
        directory = std::filesystem::path(home) / "Library/Application Support/asr-tool";
    }
    if (!directory.is_absolute()) throw std::runtime_error("The task directory must be absolute");
    if (mkdir(directory.c_str(), 0700) != 0 && errno != EEXIST)
        throw std::system_error(errno, std::generic_category(), "Create private task directory");
    struct stat info{};
    if (lstat(directory.c_str(), &info) != 0 || !S_ISDIR(info.st_mode) ||
        info.st_uid != getuid() || (info.st_mode & 0077) != 0)
        throw std::runtime_error("The task directory must be private and owned by the current user");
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
    if (phase == "preparing") parsed_phase = TranscriptionPhase::Preparing;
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

void print_status(const FileTask& task, const std::optional<TranscriptionProgress>& progress = {}) {
    // IDs are generated by the store. Error codes written by this worker are fixed literals.
    std::cout << "{\"id\":\"" << task.id << "\",\"state\":\"" << state_name(task.state)
              << "\",\"attempt\":" << task.attempt;
    if (task.previous_id) std::cout << ",\"previous_id\":\"" << *task.previous_id << '"';
    if (task.error_code) std::cout << ",\"error_code\":\"" << *task.error_code << '"';
    if (progress) {
        std::cout << ",\"progress\":{\"phase\":\"" << phase_name(progress->phase)
                  << "\",\"completed\":" << progress->completed << ",\"total\":" << progress->total << '}';
    }
    std::cout << '}' << std::endl;
}

void require_spawn(int code) {
    if (code) throw std::system_error(code, std::generic_category(), "Start transcription worker");
}

pid_t start_transcriber(const FileTask& task, const std::filesystem::path& target,
                        const WorkerLease& lease) {
    uint32_t size = 0;
    _NSGetExecutablePath(nullptr, &size);
    std::string executable(size, '\0');
    if (_NSGetExecutablePath(executable.data(), &size) != 0)
        throw std::runtime_error("Cannot locate the transcription executable");
    executable.resize(std::char_traits<char>::length(executable.c_str()));
    std::vector<std::string> args{executable, task.request.source_path, "-o", target.string()};
    if (!task.speakers) args.emplace_back("--no-speakers");
    if (!task.request.prompt.empty()) {
        args.emplace_back("-p");
        args.push_back(task.request.prompt);
    }
    if (task.request.language != "auto") {
        args.emplace_back("-l");
        args.push_back(task.request.language);
    }
    std::vector<char*> argv;
    for (auto& arg : args) argv.push_back(arg.data());
    argv.push_back(nullptr);

    const std::string parent_variable = "ASR_INTERNAL_TASK_PARENT_PID=";
    std::vector<std::string> environment;
    for (char** entry = environ; *entry; ++entry) {
        if (std::string_view(*entry).rfind(parent_variable, 0) != 0) environment.emplace_back(*entry);
    }
    environment.push_back(parent_variable + std::to_string(getpid()));
    std::vector<char*> envp;
    for (auto& entry : environment) envp.push_back(entry.data());
    envp.push_back(nullptr);

    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attributes;
    require_spawn(posix_spawn_file_actions_init(&actions));
    const auto action_guard = std::unique_ptr<posix_spawn_file_actions_t, decltype(&posix_spawn_file_actions_destroy)>(
        &actions, posix_spawn_file_actions_destroy);
    require_spawn(posix_spawnattr_init(&attributes));
    const auto attr_guard = std::unique_ptr<posix_spawnattr_t, decltype(&posix_spawnattr_destroy)>(
        &attributes, posix_spawnattr_destroy);
    require_spawn(posix_spawn_file_actions_adddup2(&actions, STDERR_FILENO, STDOUT_FILENO));
    // If the controller dies, retain the lease until its native worker stops.
    const int inherited_lease = lease.descriptor() == 3 ? 4 : 3;
    require_spawn(posix_spawn_file_actions_adddup2(&actions, lease.descriptor(), inherited_lease));
    require_spawn(posix_spawnattr_setflags(&attributes, POSIX_SPAWN_SETPGROUP));
    require_spawn(posix_spawnattr_setpgroup(&attributes, 0));
    pid_t pid;
    require_spawn(posix_spawn(&pid, executable.c_str(), &actions, &attributes, argv.data(), envp.data()));
    return pid;
}

int wait_for_worker(pid_t pid, FileTaskStore& store, const std::string& id,
                    const CancellationCheck& cancelled, const std::filesystem::path& progress_directory) {
    std::optional<TranscriptionProgress> last_progress;
    const auto emit_progress = [&](const FileTask& task) {
        if (task.state != FileTaskState::Running || progress_directory.empty()) return;
        const auto current = read_progress(progress_directory);
        if (current && (!last_progress || current->phase != last_progress->phase ||
                        current->completed != last_progress->completed || current->total != last_progress->total)) {
            print_status(task, current);
            last_progress = current;
        }
    };
    std::optional<Clock::time_point> deadline;
    int status = 0;
    try {
        while (true) {
            const auto waited = waitpid(pid, &status, WNOHANG);
            if (waited == pid) {
                if (!progress_directory.empty() && !cancelled()) emit_progress(store.find(id).value());
                return WIFEXITED(status) ? WEXITSTATUS(status) : 4;
            }
            if (waited < 0) {
                if (errno == EINTR) continue;
                throw std::system_error(errno, std::generic_category(), "Wait for transcription worker");
            }
            if (!deadline) {
                if (cancelled()) store.cancel(id);
                const auto current = store.find(id).value();
                if (current.state == FileTaskState::Cancelled) {
                    kill(pid, SIGTERM);
                    deadline = Clock::now() + std::chrono::seconds(3);
                } else {
                    emit_progress(current);
                }
            } else if (Clock::now() >= *deadline) {
                kill(-pid, SIGKILL);
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
    } catch (...) {
        kill(-pid, SIGKILL);
        while (waitpid(pid, &status, 0) == -1 && errno == EINTR) {}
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

int execute(FileTaskStore& store, const std::filesystem::path& directory, const std::string& id,
            const WorkerLease& lease, const CancellationCheck& cancelled, bool stream_progress = false) {
    const auto task = store.find(id).value();
    print_status(task);
    try {
        if (cancelled()) store.cancel(id);
        if (store.start(id, R"({"entry":"asr-tool","format":"json"})")) {
            TemporaryDirectory staging(directory);
            store.remember_staging(id, staging.path().filename().string());
            const auto target = staging.path() / "transcript.json";
            const auto status = wait_for_worker(start_transcriber(task, target, lease), store, id, cancelled,
                stream_progress ? staging.path() : std::filesystem::path{});
            if (cancelled() || status == 130) store.cancel(id);
            if (status == 0 && store.find(id).value().state == FileTaskState::Running) {
                std::ifstream file(target, std::ios::binary);
                const std::string transcript((std::istreambuf_iterator<char>(file)), {});
                if (!valid_utf8(transcript) || !store.publish(id, transcript))
                    store.fail(id, "invalid_result_or_source_changed");
            } else if (status != 0) {
                store.fail(id, status == 2 ? "ffmpeg_unavailable" :
                               status == 3 ? "model_unavailable" : "transcription_failed");
            }
        }
    } catch (...) {
        store.fail(id, "worker_error");
        throw;
    }
    const auto final = store.find(id).value();
    print_status(final);
    if (final.state == FileTaskState::Succeeded) return 0;
    return final.state == FileTaskState::Cancelled ? 130 : 4;
}

}  // namespace

TranscriptionProgressSink task_progress_sink(const std::filesystem::path& task_output) {
    const auto staging = task_output.parent_path();
    if (task_output.filename() != "transcript.json" ||
        !is_staging_name(staging.filename()) || staging.parent_path() != task_directory())
        return {};
    return [staging, enabled = true](const TranscriptionProgress& progress) mutable {
        if (!enabled) return;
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

int run_file_task_command(int argc, char* argv[], SourceFingerprint fingerprint,
                          const CancellationCheck& cancelled) {
    const std::string operation = argc >= 3 ? argv[2] : "";
    const bool run = operation == "run";
    bool no_speakers = false, valid = argc >= 4;
    bool stream_progress = false;
    OutputFormat result_format = OutputFormat::Json;
    std::string prompt;
    std::string language = "auto";
    if (run) {
        for (int i = 4; i < argc; ++i) {
            const std::string option = argv[i];
            if (option == "--no-speakers") no_speakers = true;
            else if (option == "--progress") stream_progress = true;
            else if ((option == "-p" || option == "--prompt") && i + 1 < argc) prompt = argv[++i];
            else if ((option == "-l" || option == "--language") && i + 1 < argc) language = argv[++i];
            else { valid = false; break; }
        }
    } else if (operation == "result" && argc == 6 &&
               (std::string_view(argv[4]) == "-f" || std::string_view(argv[4]) == "--format")) {
        const std::string_view format = argv[5];
        if (format == "srt") result_format = OutputFormat::Srt;
        else if (format == "vtt") result_format = OutputFormat::Vtt;
        else valid = format == "json";
    } else {
        valid = argc == 4;
    }
    if ((!run && operation != "retry" && operation != "status" &&
         operation != "cancel" && operation != "result") || !valid) {
        std::cerr << "Usage: asr-tool task run FILE [-p TERMS] [-l LANGUAGE] [--no-speakers] [--progress]\n"
                     "       asr-tool task {status|cancel|retry} TASK_ID\n"
                     "       asr-tool task result TASK_ID [-f json|srt|vtt]\n";
        return operation.empty() || operation == "--help" ? 0 : 1;
    }
    if (language != "auto" && whisper_lang_id(language.c_str()) < 0) {
        std::cerr << "[ERROR] 不支持的语言: " << language << '\n';
        return 1;
    }
    const std::string argument = argv[3];
    const auto directory = task_directory();
    FileTaskStore store(directory / "tasks.sqlite3");
    if (run || operation == "retry") {
        WorkerLease lease(directory / "worker.lock");
        clean_staging(store, directory);
        store.mark_interrupted();
        if (run) {
            const auto input = std::filesystem::canonical(argument);
            const auto hash = checked_source(input, fingerprint, cancelled);
            return execute(store, directory,
                           store.submit({input.string(), hash, no_speakers ? speakers_disabled : speakers_enabled,
                                         prompt, language}),
                           lease, cancelled, stream_progress);
        }
        const auto original = store.find(argument);
        if (!original) throw std::runtime_error("Unknown task ID");
        const auto hash = checked_source(original->request.source_path, fingerprint, cancelled);
        if (original->state == FileTaskState::Queued && hash == original->request.source_sha256) {
            // The exclusive lease proves that this command's predecessor is no longer running.
            // Retire its unclaimed attempt before creating the normal retry lineage.
            store.cancel(argument);
        }
        const auto retry = store.retry(argument, hash);
        if (!retry) throw std::runtime_error("The task is not terminal or the original recording has changed");
        return execute(store, directory, *retry, lease, cancelled);
    }
    auto task = store.find(argument);
    if (!task) throw std::runtime_error("Unknown task ID");
    if ((operation == "status" || operation == "cancel") && task->state == FileTaskState::Running &&
        !worker_is_active(directory / "worker.lock")) {
        // A task ID is never reused. Refresh after probing the lease in case the worker finished.
        task = store.find(argument);
        if (task->state == FileTaskState::Running) {
            if (operation == "cancel") store.fail(argument, "interrupted");
            task->state = FileTaskState::Failed;
            task->error_code = "interrupted";
        }
    }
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
        print_status(*task, read_task_progress(store, directory, *task));
    }
    return 0;
}

}  // namespace asr::tasks
