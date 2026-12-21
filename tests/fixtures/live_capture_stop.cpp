#include "src/adapters/platform/live_capture.hpp"

#include <csignal>
#include <cstdio>
#include <utility>

struct LiveCapture::Impl {
    Sink sink;
};

LiveCapture::LiveCapture(Sink sink, LiveCaptureConfig)
    : impl_(std::make_unique<Impl>(Impl{std::move(sink)})) {}
LiveCapture::~LiveCapture() = default;
bool LiveCapture::start() {
    // Exact digital silence bypasses review. A short pulse starts a real stream.
    std::vector<float> samples(16000, 0.0f);
    samples.front() = 0.1f;
    impl_->sink(samples);
    std::fprintf(stderr, "ASR_TEST_STOP\n");
    std::raise(SIGINT);
    return true;
}
void LiveCapture::stop() {}
bool LiveCapture::failed() const { return false; }
bool LiveCapture::sink_failed() const { return false; }
std::string LiveCapture::error_message() const { return {}; }
