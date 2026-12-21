#include "src/adapters/platform/live_capture.hpp"

struct LiveCapture::Impl {};

LiveCapture::LiveCapture(Sink, LiveCaptureConfig) : impl_(std::make_unique<Impl>()) {}
LiveCapture::~LiveCapture() = default;
bool LiveCapture::start() { return false; }
void LiveCapture::stop() {}
bool LiveCapture::failed() const { return true; }
bool LiveCapture::sink_failed() const { return false; }
std::string LiveCapture::error_message() const { return "injected capture start failure"; }
