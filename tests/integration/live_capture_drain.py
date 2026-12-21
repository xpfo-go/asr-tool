"""Exercise the macOS capture queue and resampler without opening a microphone."""

from pathlib import Path
import subprocess
import tempfile


# Replace only the device setup. A blocked sink proves stop_input() need not
# wait for recognition. CTest's timeout catches a premature join.
DEVICE = r"""
#include <future>
#include <cstdio>

static int rate, block, frames;

bool LiveCapture::start() {
    auto format = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:rate channels:1];
    impl_->output_format = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:16000 channels:1];
    impl_->converter = [[AVAudioConverter alloc] initFromFormat:format toFormat:impl_->output_format];
    if (!impl_->converter) return false;
    impl_->started = true;
    impl_->worker = std::thread(&Impl::consume, impl_.get());
    auto buf = [[AVAudioPCMBuffer alloc] initWithPCMFormat:format frameCapacity:block];
    for (int pos = 0; pos < frames; pos += block) {
        @autoreleasepool {
            int n = std::min(block, frames - pos);
            buf.frameLength = n;
            for (int i = 0; i < n; ++i)
                buf.floatChannelData[0][i] = pos + i >= frames - 100 ? .5f : 0.f;
            impl_->enqueue(buf);
        }
    }
    return true;
}
"""

MAIN = r"""
static void check(int hz, int chunk, int count) {
    rate = hz;
    block = chunk;
    frames = count;
    std::promise<void> release;
    auto gate = release.get_future();
    std::vector<float> samples;
    LiveCaptureConfig config;
    config.max_buffered_samples = 96000;
    LiveCapture capture([&](const auto& pcm) {
        gate.wait();
        samples.insert(samples.end(), pcm.begin(), pcm.end());
    }, config);
    if (!capture.start()) std::abort();
    capture.stop_input();
    capture.stop_input();
    release.set_value();
    capture.stop();
    capture.stop();
    size_t expected = count * 16000LL / hz;
    if (capture.failed() || samples.size() != expected ||
        (expected && *std::max_element(samples.end() - std::min<size_t>(expected, 16),
                                       samples.end()) < .2f)) {
        std::fprintf(stderr, "rate=%d block=%d frames=%d output=%zu expected=%zu %s\n",
                     hz, chunk, count, samples.size(), expected, capture.error_message().c_str());
        std::abort();
    }
}

int main() {
    for (int hz : {16000, 44100, 48000, 96000}) {
        @autoreleasepool {
            check(hz, 1024, 0);
            check(hz, hz - 1, hz); // Single-frame final callback.
            for (int chunk : {64, 128, 256, 1024, 4800})
                check(hz, chunk, hz * 5);
        }
    }
}
"""


def main():
    root = Path(__file__).resolve().parents[2]
    source = (root / "src/adapters/platform/live_capture.mm").read_text()
    with tempfile.TemporaryDirectory(prefix="capture-drain-") as folder:
        test = Path(folder) / "drain.mm"
        exe = test.with_suffix("")
        test.write_text(source[:source.index("bool LiveCapture::start()")] + DEVICE +
                        source[source.index("void LiveCapture::stop()"):] + MAIN)
        subprocess.run(["clang++", "-std=c++17", "-fobjc-arc", "-O2", "-I", root,
                        test, "-framework", "Foundation", "-framework", "AVFoundation", "-o", exe],
                       check=True)
        subprocess.run([exe], check=True, timeout=15)


if __name__ == "__main__":
    main()
