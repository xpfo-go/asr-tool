#include "src/adapters/platform/worker_process.hpp"

#ifdef _WIN32
#include <cstdlib>
#include <string>

namespace asr::tasks {

bool worker_is_active(const std::filesystem::path& path) {
    windows::Handle file(CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                     nullptr, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, nullptr));
    if (file.get() != INVALID_HANDLE_VALUE) return false;
    if (GetLastError() == ERROR_SHARING_VIOLATION) return true;
    windows::fail("Inspect task worker lease");
}

Worker start_transcriber(std::vector<std::string> args, const WorkerLease&) {
    std::vector<std::filesystem::path> command;
    for (const auto& arg : args) command.push_back(std::filesystem::u8path(arg));
    // Match the POSIX task marker so the CLI child returns model diagnostics.
    _wputenv_s(L"ASR_INTERNAL_TASK_PARENT_PID", std::to_wstring(GetCurrentProcessId()).c_str());
    return Worker(command, true);
}

}  // namespace asr::tasks
#else
#include <memory>
#include <spawn.h>
#include <string_view>

extern char** environ;

namespace asr::tasks {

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

static void require_spawn(int code) {
    if (code) throw std::system_error(code, std::generic_category(), "Start transcription worker");
}

pid_t start_transcriber(std::vector<std::string> args, const WorkerLease& lease) {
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
    require_spawn(posix_spawnp(&pid, args.front().c_str(), &actions, &attributes, argv.data(), envp.data()));
    return pid;
}

}  // namespace asr::tasks
#endif
