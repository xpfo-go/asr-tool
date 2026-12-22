#pragma once

#include <cerrno>
#include <filesystem>
#include <string>
#include <system_error>
#include <vector>
#ifdef _WIN32
#include "src/adapters/platform/windows_process.hpp"

namespace asr::tasks {

class WorkerLease {
    windows::Handle file;
public:
    explicit WorkerLease(const std::filesystem::path& path)
        : file(CreateFileW(path.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_ALWAYS,
                           FILE_FLAG_OPEN_REPARSE_POINT, nullptr)) {
        if (file.get() == INVALID_HANDLE_VALUE) {
            if (GetLastError() == ERROR_SHARING_VIOLATION) throw std::runtime_error("A file task is already executing");
            windows::fail("Open task worker lease");
        }
    }
};
using Worker = windows::Process;
#else
#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>

namespace asr::tasks {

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

using Worker = pid_t;
#endif

bool worker_is_active(const std::filesystem::path& path);
Worker start_transcriber(std::vector<std::string> args, const WorkerLease& lease);

}  // namespace asr::tasks
