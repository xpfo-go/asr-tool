#include "src/adapters/platform/live_capture.hpp"

#import <AVFoundation/AVFoundation.h>

#include <algorithm>
#include <cmath>
#include <condition_variable>
#include <deque>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <utility>

namespace {

std::string ns_error(NSError* error, const char* fallback) {
    if (error && error.localizedDescription.UTF8String) {
        return error.localizedDescription.UTF8String;
    }
    return fallback;
}

}  // namespace

struct LiveCapture::Impl {
    Impl(Sink output, LiveCaptureConfig capture_config)
        : sink(std::move(output)), config(capture_config) {}

    Sink sink;
    LiveCaptureConfig config;
    AVAudioEngine* engine = nil;
    AVAudioConverter* converter = nil;
    AVAudioFormat* output_format = nil;
    std::deque<std::vector<float>> pending;
    size_t pending_samples = 0;
    mutable std::mutex mutex;
    std::condition_variable changed;
    std::thread worker;
    std::string error;
    bool sink_error = false;
    bool started = false;
    bool stopping = false;
    // Serialize the last tap with end-of-stream. Never hold the queue lock
    // while waiting for AVAudioEngine to disconnect its input.
    std::mutex conversion;
    bool closed = false;

    void fail_locked(const std::string& message, bool from_sink = false) {
        if (error.empty()) error = message;
        stopping = true;
        // A capture fault closes the producer. The worker can still deliver
        // packets already accepted, unless the consumer itself failed.
        if (from_sink) {
            sink_error = true;
            pending.clear();
            pending_samples = 0;
        }
    }

    void enqueue(AVAudioPCMBuffer* input) {
        if (!input || input.frameLength == 0) return;
        std::lock_guard<std::mutex> guard(conversion);
        if (closed) return;

        const double source_rate = input.format.sampleRate;
        if (!(source_rate > 0.0)) {
            std::lock_guard<std::mutex> lock(mutex);
            fail_locked("麦克风返回了无效采样率");
            changed.notify_one();
            return;
        }
        const AVAudioFrameCount capacity = static_cast<AVAudioFrameCount>(
            std::ceil(static_cast<double>(input.frameLength) * config.sample_rate / source_rate) + 8);
        convert(input, capacity);
    }

    void convert(AVAudioPCMBuffer* input, AVAudioFrameCount capacity) {
        AVAudioPCMBuffer* converted = [[AVAudioPCMBuffer alloc]
            initWithPCMFormat:output_format frameCapacity:capacity];
        if (!converted) {
            std::lock_guard<std::mutex> lock(mutex);
            fail_locked("无法分配麦克风重采样缓冲区");
            changed.notify_one();
            return;
        }

        __block bool consumed = false;
        for (;;) {
            NSError* conversion_error = nil;
            converted.frameLength = 0;
            const auto status = [converter
                convertToBuffer:converted
                error:&conversion_error
                withInputFromBlock:^AVAudioBuffer*(AVAudioPacketCount, AVAudioConverterInputStatus* out_status) {
                    if (!input || consumed) {
                        *out_status = input ? AVAudioConverterInputStatus_NoDataNow : AVAudioConverterInputStatus_EndOfStream;
                        return nil;
                    }
                    consumed = true;
                    *out_status = AVAudioConverterInputStatus_HaveData;
                    return input;
                }];
            if (status == AVAudioConverterOutputStatus_Error ||
                (!converted.frameLength && status != AVAudioConverterOutputStatus_EndOfStream &&
                 !(consumed && status == AVAudioConverterOutputStatus_InputRanDry))) {
                std::lock_guard<std::mutex> lock(mutex);
                fail_locked(ns_error(conversion_error, "麦克风音频重采样失败"));
                changed.notify_one();
                return;
            }
            if (converted.frameLength && !queue(converted)) return;
            if (status == AVAudioConverterOutputStatus_EndOfStream || consumed) return;
        }
    }

    bool queue(AVAudioPCMBuffer* converted) {
        const float* channel = converted.floatChannelData ? converted.floatChannelData[0] : nullptr;
        if (!channel) {
            std::lock_guard<std::mutex> lock(mutex);
            fail_locked("麦克风重采样没有返回浮点音频");
            changed.notify_one();
            return false;
        }
        std::vector<float> samples(channel, channel + converted.frameLength);
        {
            std::lock_guard<std::mutex> lock(mutex);
            if (stopping) return false;
            if (samples.size() > config.max_buffered_samples - pending_samples) {
                fail_locked("麦克风处理速度落后，采集队列已满");
                changed.notify_one();
                return false;
            }
            pending_samples += samples.size();
            pending.push_back(std::move(samples));
        }
        changed.notify_one();
        return true;
    }

    void consume() {
        for (;;) {
            std::vector<float> samples;
            {
                std::unique_lock<std::mutex> lock(mutex);
                changed.wait(lock, [&] { return stopping || !pending.empty(); });
                if (pending.empty()) return;
                samples = std::move(pending.front());
                pending.pop_front();
                pending_samples -= samples.size();
            }
            try {
                sink(samples);
            } catch (const std::exception& exception) {
                std::lock_guard<std::mutex> lock(mutex);
                const std::string message = exception.what();
                fail_locked(message.empty() ? "实时识别线程失败" : message, true);
                changed.notify_one();
                return;
            } catch (...) {
                std::lock_guard<std::mutex> lock(mutex);
                fail_locked("实时识别线程失败", true);
                changed.notify_one();
                return;
            }
        }
    }
};

LiveCapture::LiveCapture(Sink sink, LiveCaptureConfig config)
    : impl_(std::make_shared<Impl>(std::move(sink), config)) {
    if (!impl_->sink) throw std::invalid_argument("Missing live capture sink");
    if (impl_->config.sample_rate != 16000 || impl_->config.max_buffered_samples == 0) {
        throw std::invalid_argument("Invalid live capture configuration");
    }
}

LiveCapture::~LiveCapture() {
    stop();
}

bool LiveCapture::start() {
    if (impl_->started || impl_->worker.joinable()) return false;
    // A late callback from a previous tap must never enter a new session.
    if (impl_->engine) impl_ = std::make_shared<Impl>(impl_->sink, impl_->config);

    impl_->engine = [[AVAudioEngine alloc] init];
    AVAudioInputNode* input = impl_->engine.inputNode;
    AVAudioFormat* input_format = [input outputFormatForBus:0];
    if (!input_format || input_format.sampleRate <= 0.0 || input_format.channelCount == 0) {
        impl_->error = "无法读取默认麦克风格式，请检查麦克风权限";
        return false;
    }
    impl_->output_format = [[AVAudioFormat alloc]
        initStandardFormatWithSampleRate:impl_->config.sample_rate channels:1];
    impl_->converter = [[AVAudioConverter alloc]
        initFromFormat:input_format toFormat:impl_->output_format];
    if (!impl_->converter) {
        impl_->error = "无法初始化麦克风重采样器";
        return false;
    }

    std::weak_ptr<Impl> weak = impl_;
    [input installTapOnBus:0
                bufferSize:static_cast<AVAudioFrameCount>(impl_->config.callback_frames)
                    format:input_format
                     block:^(AVAudioPCMBuffer* buffer, AVAudioTime*) {
                         if (auto state = weak.lock()) state->enqueue(buffer);
                     }];
    [impl_->engine prepare];
    NSError* start_error = nil;
    if (![impl_->engine startAndReturnError:&start_error]) {
        [input removeTapOnBus:0];
        impl_->error = ns_error(start_error, "无法启动默认麦克风，请检查系统权限和输入设备");
        return false;
    }
    impl_->started = true;
    impl_->worker = std::thread(&Impl::consume, impl_.get());
    return true;
}

void LiveCapture::stop() {
    stop_input();
    if (impl_->worker.joinable()) impl_->worker.join();
}

void LiveCapture::stop_input() {
    AVAudioEngine* engine = nil;
    AVAudioInputNode* input = nil;
    {
        std::lock_guard<std::mutex> lock(impl_->mutex);
        if (!impl_->started) return;
        engine = impl_->engine;
        input = engine ? engine.inputNode : nil;
    }
    if (engine) [engine stop];
    if (input) [input removeTapOnBus:0];
    {
        std::lock_guard<std::mutex> guard(impl_->conversion);
        impl_->closed = true;
        if (impl_->converter && !failed()) impl_->convert(nil, 4096);
    }
    {
        std::lock_guard<std::mutex> lock(impl_->mutex);
        impl_->stopping = true;
        impl_->started = false;
    }
    impl_->changed.notify_all();
}

bool LiveCapture::failed() const {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    return !impl_->error.empty();
}

bool LiveCapture::sink_failed() const {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    return impl_->sink_error;
}

std::string LiveCapture::error_message() const {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    return impl_->error;
}
