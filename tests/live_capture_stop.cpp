#include "live_capture.hpp"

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
    impl_->sink(std::vector<float>(16000, 0.0f));
    std::fprintf(stderr, "ASR_TEST_STOP\n");
    std::raise(SIGINT);
    return true;
}
void LiveCapture::stop() {}
bool LiveCapture::failed() const { return false; }
bool LiveCapture::sink_failed() const { return false; }
std::string LiveCapture::error_message() const { return {}; }
