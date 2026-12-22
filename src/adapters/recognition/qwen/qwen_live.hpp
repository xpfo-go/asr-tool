#pragma once

#include "src/domains/dictation/live.hpp"
#include <sys/types.h>

// One resident sandboxed decoder. Only the live queue's worker calls review().
class QwenLive {
public:
    explicit QwenLive(bool english = false);
    ~QwenLive();
    QwenLive(const QwenLive&) = delete;
    QwenLive& operator=(const QwenLive&) = delete;
    const char* backend() const { return backend_; }
    bool connected() const { return channel_ >= 0; }
    LiveReviewResult review(const std::vector<float>& audio);

private:
    void close_worker(bool allow_cleanup = false);
    int channel_ = -1;
    pid_t pid_ = -1;
    const char* backend_ = "unknown";
};
