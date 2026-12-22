#include "src/adapters/recognition/qwen/qwen_live.hpp"
#include "src/domains/transcripts/text.hpp"

#include <cerrno>
#include <csignal>
#include <cstdlib>
#include <filesystem>
#include <poll.h>
#include <spawn.h>
#include <stdexcept>
#include <sys/socket.h>
#include <sys/wait.h>
#include <thread>
#include <type_traits>
#include <unistd.h>

extern char** environ;

namespace {
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

struct Channel {
    int fd[2];
    Channel() {
        if (socketpair(AF_UNIX, SOCK_STREAM, 0, fd))
            throw std::runtime_error("Cannot open reviewer channel");
    }
    ~Channel() { for (int i : fd) if (i >= 0) close(i); }
};

void check(int error) {
    if (error) throw std::runtime_error("Cannot start local Qwen reviewer");
}

pid_t spawn_worker(int fd, bool english) {
    const char* root = std::getenv("ASR_QWEN_LIVE_HOME");
    const char* home = std::getenv("HOME");
    const auto path = root && *root ? std::filesystem::path(root) :
        std::filesystem::path(home ? home : "") / "Library/Application Support/asr-tool/qwen-live";
    if (!path.is_absolute() || !std::filesystem::is_regular_file(path / "asr/qwen_live.py") ||
        access((path / "venv/bin/python").c_str(), X_OK))
        throw std::runtime_error("Configure Qwen review with tools/setup/setup-qwen.sh --live");
    std::vector<std::string> args{"/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
        (path / "venv/bin/python").string(), "-E", "-s", "-B", (path / "asr/qwen_live.py").string()};
    if (english) args.emplace_back("--english");
    std::vector<char*> argv;
    for (auto& s : args) argv.push_back(s.data());
    argv.push_back(nullptr);

    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attr;
    check(posix_spawn_file_actions_init(&actions));
    const auto cleanup = std::unique_ptr<posix_spawn_file_actions_t, decltype(&posix_spawn_file_actions_destroy)>(
        &actions, &posix_spawn_file_actions_destroy);
    check(posix_spawnattr_init(&attr));
    const auto release = std::unique_ptr<posix_spawnattr_t, decltype(&posix_spawnattr_destroy)>(
        &attr, &posix_spawnattr_destroy);
    check(posix_spawnattr_setflags(&attr, POSIX_SPAWN_CLOEXEC_DEFAULT));
    check(posix_spawn_file_actions_adddup2(&actions, fd, STDIN_FILENO));
    check(posix_spawn_file_actions_adddup2(&actions, fd, STDOUT_FILENO));
    check(posix_spawn_file_actions_addinherit_np(&actions, STDERR_FILENO));
    pid_t pid;
    check(posix_spawn(&pid, argv[0], &actions, &attr, argv.data(), environ));
    return pid;
}

// All partial reads and writes share one deadline per request.
// A const source sends bytes. A mutable destination receives them.
template <typename T>
void transfer(int fd, T* data, size_t bytes, Clock::time_point deadline) {
    constexpr bool writing = std::is_const_v<T>;
    pollfd p{fd, writing ? POLLOUT : POLLIN, 0};
    size_t offset = 0;
    while (offset < bytes) {
        const auto left = std::chrono::ceil<std::chrono::milliseconds>(deadline - Clock::now());
        if (left <= 0ms) throw std::runtime_error("Review timed out");
        const int ready = poll(&p, 1, static_cast<int>(left.count()));
        if (ready < 0 && errno == EINTR) continue;
        if (ready <= 0 || !(p.revents & p.events)) throw std::runtime_error("Reviewer unavailable");
        ssize_t n;
        if constexpr (writing)
            n = send(fd, reinterpret_cast<const char*>(data) + offset, bytes - offset, MSG_DONTWAIT);
        else
            n = recv(fd, reinterpret_cast<char*>(data) + offset, bytes - offset, MSG_DONTWAIT);
        if (n < 0 && (errno == EINTR || errno == EAGAIN)) continue;
        if (n <= 0) throw std::runtime_error("Reviewer disconnected");
        offset += n;
    }
}

std::string response(int fd, Clock::time_point deadline) {
    uint32_t length = 0;
    transfer(fd, &length, sizeof(length), deadline);
    if (length > 8192) throw std::runtime_error("Oversized review");
    std::string text(length, '\0');
    transfer(fd, text.data(), length, deadline);
    if (!valid_utf8(text) || text.find('\0') != std::string::npos)
        throw std::runtime_error("Invalid review");
    return text;
}
}  // namespace

QwenLive::QwenLive(bool english) {
    Channel channel;
    int enabled = 1;
    check(setsockopt(channel.fd[0], SOL_SOCKET, SO_NOSIGPIPE, &enabled, sizeof(enabled)));
    pid_ = spawn_worker(channel.fd[1], english);
    close(channel.fd[1]);
    channel.fd[1] = -1;
    std::swap(channel_, channel.fd[0]);
    try {
        // Older installed workers ignore arguments and always force Chinese.
        const std::string expected = english ? "ready-en" : "ready";
        const auto greeting = response(channel_, Clock::now() + 60s);
        if (greeting == expected + ":metal") backend_ = "metal";
        else if (greeting == expected + ":cpu") backend_ = "cpu";
        else if (greeting != expected) throw std::runtime_error("Invalid reviewer handshake");
    } catch (...) {
        close_worker(true);
        throw;
    }
}

QwenLive::~QwenLive() { close_worker(true); }

void QwenLive::close_worker(bool allow_cleanup) {
    if (channel_ >= 0) close(channel_);
    channel_ = -1;
    if (pid_ > 0) {
        // EOF lets the resident Python process release MLX resources. Keep
        // this grace period off the utterance timeout and recovery path.
        if (allow_cleanup) {
            const auto deadline = Clock::now() + 500ms;
            do {
                const auto done = waitpid(pid_, nullptr, WNOHANG);
                if (done == pid_ || (done < 0 && errno == ECHILD)) {
                    pid_ = -1;
                    return;
                }
                std::this_thread::sleep_for(10ms);
            } while (Clock::now() < deadline);
        }
        kill(pid_, SIGKILL);
        while (waitpid(pid_, nullptr, 0) < 0 && errno == EINTR) {}
        pid_ = -1;
    }
}

LiveReviewResult QwenLive::review(const std::vector<float>& audio) {
    if (connected() && !audio.empty() && audio.size() <= LIVE_REVIEW_SAMPLE_LIMIT) {
        try {
            const auto deadline = Clock::now() + 2s;
            const uint32_t count = static_cast<uint32_t>(audio.size());
            transfer(channel_, &count, sizeof(count), deadline);
            transfer(channel_, audio.data(), audio.size() * sizeof(float), deadline);
            auto text = response(channel_, deadline);
            if (!text.empty()) return {std::move(text), true, "", true, true, true};
        } catch (...) {
            // Never reuse a partially transferred frame for another utterance.
            close_worker();
        }
    }
    return {"", false, "review_failed", false};
}
